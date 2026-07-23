"""Cheap website scoring (plan stage 2). No heavy AI — just HTML/head heuristics.

`analyze_html` is a pure function (html + url + fetch metadata -> score & issues) so it is
unit-testable without network. `score_website` wraps it with a real fetch via SimpleWebLoader.

Score is a simple count of passed checks out of `len(WEIGHTS)` (each check is worth 1
point), so the dashboard reads it as "N/11". `issues` are human-readable pitch bullets for
the outreach email/call ("No HTTPS", "Not mobile-friendly", ...).
"""

from __future__ import annotations

import datetime
import re
import time
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

from scraper.web_loader import SimpleWebLoader

# Each check is worth 1 point; the score is the count of checks passed, out of len(WEIGHTS).
WEIGHTS = {
    "reachable": 1,
    "https": 1,
    "mobile_viewport": 1,
    "title": 1,
    "meta_description": 1,
    "h1": 1,
    "structured_data": 1,
    "open_graph": 1,
    "modern_markup": 1,
    "fast_load": 1,
    "fresh_copyright": 1,
}

# Total number of checks — the denominator shown on the dashboard ("N/11").
TOTAL_CHECKS = len(WEIGHTS)

# Human-readable names for the score breakdown shown on the lead analysis page.
CHECK_LABELS = {
    "reachable": "Site reachable",
    "https": "HTTPS / SSL",
    "mobile_viewport": "Mobile viewport",
    "title": "Page title",
    "meta_description": "Meta description",
    "h1": "H1 heading",
    "structured_data": "Structured data (schema.org)",
    "open_graph": "Open Graph / social preview",
    "modern_markup": "Modern markup",
    "fast_load": "Load speed",
    "fresh_copyright": "Fresh copyright year",
}

SLOW_LOAD_SECONDS = 3.0
LEGACY_TAGS = ("font", "center", "marquee", "blink")
YEAR_RE = re.compile(r"(?:©|&copy;|copyright)\s*[^\d]{0,10}(\d{4})", re.IGNORECASE)


@dataclass
class SiteReport:
    score: int
    issues: list[str] = field(default_factory=list)
    passed: list[str] = field(default_factory=list)
    reachable: bool = True
    #: Per-check breakdown, one dict per WEIGHTS entry: key/label/weight/earned/passed/issue.
    #: This is what the dashboard renders to explain *why* the score is what it is.
    checks: list[dict] = field(default_factory=list)
    elapsed: float = 0.0


def _unreachable_report(url: str) -> SiteReport:
    return SiteReport(
        score=0,
        issues=["Website is unreachable or broken"],
        reachable=False,
        checks=[
            {
                "key": "reachable",
                "label": CHECK_LABELS["reachable"],
                "weight": WEIGHTS["reachable"],
                "earned": 0,
                "passed": False,
                "issue": "Website is unreachable or broken",
            }
        ],
    )


def analyze_html(
    html: str,
    url: str,
    *,
    elapsed: float = 0.0,
    reachable: bool = True,
) -> SiteReport:
    if not reachable:
        return _unreachable_report(url)

    soup = BeautifulSoup(html, "html.parser")
    earned = 0
    issues: list[str] = []
    passed: list[str] = []
    checks: list[dict] = []

    def award(key: str, ok: bool, issue: str):
        nonlocal earned
        if ok:
            earned += WEIGHTS[key]
            passed.append(key)
        else:
            issues.append(issue)
        checks.append(
            {
                "key": key,
                "label": CHECK_LABELS[key],
                "weight": WEIGHTS[key],
                "earned": WEIGHTS[key] if ok else 0,
                "passed": ok,
                "issue": "" if ok else issue,
            }
        )

    # Reachable (we got HTML back at all).
    award("reachable", True, "")

    # HTTPS.
    award(
        "https",
        url.lower().startswith("https://"),
        "No HTTPS / SSL — insecure, hurts trust and SEO",
    )

    # Mobile viewport.
    viewport = soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)})
    award("mobile_viewport", viewport is not None, "Not mobile-friendly (no viewport meta tag)")

    # Title.
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    award("title", bool(title), "Missing page title")

    # Meta description.
    desc = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    has_desc = bool(desc and desc.get("content", "").strip())
    award("meta_description", has_desc, "Missing meta description (weak search snippet)")

    # H1.
    award("h1", soup.find("h1") is not None, "No H1 heading (poor on-page SEO)")

    # Structured data (schema.org).
    has_ldjson = soup.find("script", attrs={"type": "application/ld+json"}) is not None
    has_microdata = soup.find(attrs={"itemtype": re.compile("schema.org", re.I)}) is not None
    award(
        "structured_data",
        has_ldjson or has_microdata,
        "No structured data (missing LocalBusiness schema for Google)",
    )

    # Open Graph / social preview.
    has_og = soup.find("meta", attrs={"property": re.compile("^og:", re.I)}) is not None
    award("open_graph", has_og, "No social preview tags (bad link sharing)")

    # Modern markup (penalize legacy tags / heavy table layout / inline styles).
    legacy = any(soup.find(tag) is not None for tag in LEGACY_TAGS)
    tables = len(soup.find_all("table"))
    inline_styled = len(soup.find_all(style=True))
    looks_dated = legacy or tables >= 5 or inline_styled >= 30
    award("modern_markup", not looks_dated, "Outdated/legacy markup (looks old, hard to maintain)")

    # Load speed.
    fast = elapsed <= 0 or elapsed <= SLOW_LOAD_SECONDS
    award("fast_load", fast, f"Slow page load ({elapsed:.1f}s)")

    # Fresh copyright year. Not routed through `award`: a missing year counts as fresh.
    fresh = True
    stale_issue = ""
    m = YEAR_RE.search(html)
    if m:
        try:
            year = int(m.group(1))
            fresh = year >= datetime.date.today().year - 1
            if not fresh:
                stale_issue = f"Stale copyright year ({year}) — site looks abandoned"
                issues.append(stale_issue)
        except ValueError:
            pass
    if fresh:
        earned += WEIGHTS["fresh_copyright"]
        passed.append("fresh_copyright")
    checks.append(
        {
            "key": "fresh_copyright",
            "label": CHECK_LABELS["fresh_copyright"],
            "weight": WEIGHTS["fresh_copyright"],
            "earned": WEIGHTS["fresh_copyright"] if fresh else 0,
            "passed": fresh,
            "issue": stale_issue,
        }
    )

    # Upsell hook (not scored): analytics presence.
    lower = html.lower()
    if not any(
        sig in lower for sig in ("googletagmanager.com/gtag", "google-analytics.com", "gtag(")
    ):
        issues.append("No web analytics installed (can't measure visitors)")

    return SiteReport(
        score=min(earned, TOTAL_CHECKS),
        issues=issues,
        passed=passed,
        reachable=True,
        checks=checks,
        elapsed=elapsed,
    )


def score_website(url: str, timeout: int = 12) -> SiteReport:
    """Fetch `url` and score it. Returns an unreachable report on any fetch failure."""
    loader = SimpleWebLoader(url, continue_on_failure=True, timeout=timeout)
    start = time.monotonic()
    try:
        html = loader.fetch_raw(url)
    except Exception:
        return _unreachable_report(url)
    elapsed = time.monotonic() - start
    return analyze_html(html, url, elapsed=elapsed, reachable=True)
