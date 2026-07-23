"""Full-page site capture, sliced into model-readable tiles.

Shared by two callers: `apps.analysis.design_review` (scoring a site's design) and the
`ai_brand` generation tier (rebuilding it). Both need the same thing — the *whole* page,
legible.

Why tiles: a vision API downscales a submitted image so its long edge fits the model's
limit (~1568px). A 1440x9000 full-page screenshot arrives about 250px wide and its text
is unreadable, which defeats the point of looking at it. Slices of 1440x1800 land near
1254x1568 — legible, roughly 1.5k tokens each.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

logger = logging.getLogger(__name__)

DEFAULT_WIDTH = 1440
DEFAULT_TILE_HEIGHT = 1800
DEFAULT_OVERLAP = 0.1
# Runaway pages (infinite scroll, broken layout) would otherwise produce a screenshot
# tens of thousands of pixels tall. Measured in CSS px, before the retina multiplier.
MAX_PAGE_HEIGHT = 15000


@dataclass
class PageCapture:
    full_png: bytes
    tiles: list[bytes] = field(default_factory=list)
    text: str = ""
    html: str = ""
    width: int = DEFAULT_WIDTH
    height: int = 0
    truncated: bool = False


def homepage_url(url: str) -> str:
    """Reduce any site URL to its homepage (scheme + host, no path/query/fragment).

    Both callers judge the main page: a lead's stored `website` often points at a deep
    link (booking page, Linktree-style subpage) that doesn't represent the site.
    """
    parts = urlsplit(url)
    if not parts.netloc:
        return url
    return urlunsplit((parts.scheme or "https", parts.netloc, "/", "", ""))


def plan_tiles(
    height: int, tile_height: int = DEFAULT_TILE_HEIGHT, overlap: float = DEFAULT_OVERLAP
) -> list[tuple[int, int]]:
    """Return (top, bottom) pairs covering `height`, overlapping so nothing is cut in half.

    Pure function — the arithmetic is the part worth testing, and it needs no browser.
    The last tile is clamped to the page bottom rather than running past it, so tiles
    never contain blank space.
    """
    if height <= 0:
        return []
    if height <= tile_height:
        return [(0, height)]

    step = max(1, int(tile_height * (1 - overlap)))
    spans: list[tuple[int, int]] = []
    top = 0
    while top < height:
        bottom = min(top + tile_height, height)
        spans.append((top, bottom))
        if bottom >= height:
            break
        top += step
    return spans


# A cookie/consent banner covers the page and gets screenshotted instead of the site, so
# the design review scores the banner, not the design. Dismiss it first — declining (not
# accepting) is the privacy-preserving choice. Try the common consent platforms' reject
# buttons by selector, then by button text across languages, then as a last resort strip
# any leftover fixed full-screen overlay and unlock scrolling via JS.
_CONSENT_REJECT_SELECTORS = [
    "#CybotCookiebotDialogBodyButtonDecline",  # Cookiebot
    "#onetrust-reject-all-handler",  # OneTrust
    ".ot-pc-refuse-all-handler",
    "[data-testid='uc-deny-all-button']",  # Usercentrics
    "button[aria-label*='reject' i]",
    "button[aria-label*='decline' i]",
    "button[aria-label*='necessary' i]",
]
_CONSENT_REJECT_TEXTS = [
    "odmowa", "odrzuć", "reject all", "reject", "decline", "deny",
    "only necessary", "necessary only", "ablehnen", "nur notwendige",
    "tout refuser", "refuser", "rechazar", "solo necesarias", "rifiuta",
]


def _click_if_present(loc, pause_ms: int) -> bool:
    """Click a locator only if it actually exists and is visible (fast, no long waits)."""
    try:
        if loc.count() == 0 or not loc.is_visible():
            return False
        loc.click(timeout=1500)
        loc.page.wait_for_timeout(pause_ms)
        return True
    except Exception:
        return False
_CONSENT_KILL_JS = """() => {
    // Remove leftover fixed/sticky full-screen overlays (cookie walls, modals) and any
    // scroll lock they set, so the real page is what gets captured.
    const kill = [];
    for (const el of document.querySelectorAll('body *')) {
        const s = getComputedStyle(el);
        if ((s.position === 'fixed' || s.position === 'sticky') && +s.zIndex >= 1000) {
            const r = el.getBoundingClientRect();
            if (r.height > window.innerHeight * 0.5 || r.width > window.innerWidth * 0.8) {
                const id = (el.id + ' ' + el.className).toLowerCase();
                if (/cookie|consent|gdpr|cybot|onetrust|usercentrics|privacy|modal|overlay/.test(id))
                    kill.push(el);
            }
        }
    }
    kill.forEach((el) => el.remove());
    document.documentElement.style.overflow = '';
    document.body.style.overflow = '';
    return kill.length;
}"""


def _dismiss_consent(page, pause_ms: int = 400) -> None:
    """Best-effort: click a reject button, else strip the overlay, so the page is visible."""
    try:
        for selector in _CONSENT_REJECT_SELECTORS:
            if _click_if_present(page.locator(selector).first, pause_ms):
                return
        for text in _CONSENT_REJECT_TEXTS:
            if _click_if_present(page.get_by_role("button", name=text, exact=False).first, pause_ms):
                return
        # Nothing clickable matched — nuke any leftover full-screen consent overlay.
        page.evaluate(_CONSENT_KILL_JS)
    except Exception:
        logger.warning("Consent dismissal failed; capturing as-is")


# Many sites lazy-load images, maps and whole sections on scroll (IntersectionObserver,
# `loading="lazy"`). A `full_page` screenshot expands the viewport but does NOT fire those
# observers, so unscrolled blocks come out blank. Walking the page top-to-bottom first,
# pausing for each step to load, then returning to the top, makes them render.
def _trigger_lazy_load(page, step: int = 800, pause_ms: int = 200) -> None:
    try:
        page.evaluate(
            """async ({ step, pause }) => {
                const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
                let y = 0;
                // scrollHeight can grow as content loads, so re-read it each step.
                while (y < document.body.scrollHeight) {
                    window.scrollTo(0, y);
                    await sleep(pause);
                    y += step;
                }
                window.scrollTo(0, document.body.scrollHeight);
                await sleep(pause);
                window.scrollTo(0, 0);
                await sleep(pause);
            }""",
            {"step": step, "pause": pause_ms},
        )
    except Exception:
        # A page that rejects scripted scrolling is not fatal — shoot what we have.
        logger.warning("Lazy-load scroll failed; capturing without it")


def _trim(png: bytes, max_height: int, scale: int) -> bytes:
    """Cut a runaway page down to `max_height` CSS px."""
    from PIL import Image

    with Image.open(io.BytesIO(png)) as img:
        if img.height <= max_height * scale:
            return png
        buf = io.BytesIO()
        img.crop((0, 0, img.width, max_height * scale)).save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def _slice_png(png: bytes, spans: list[tuple[int, int]], scale: int) -> list[bytes]:
    """Cut the full-page PNG into tiles. Spans are in CSS px; the PNG is `scale` times that."""
    from PIL import Image

    tiles: list[bytes] = []
    with Image.open(io.BytesIO(png)) as img:
        img_w, img_h = img.size
        for top, bottom in spans:
            box = (0, min(top * scale, img_h), img_w, min(bottom * scale, img_h))
            if box[3] <= box[1]:
                continue
            buf = io.BytesIO()
            img.crop(box).save(buf, format="PNG", optimize=True)
            tiles.append(buf.getvalue())
    return tiles


def capture_page(
    url: str,
    *,
    width: int = DEFAULT_WIDTH,
    scale: int = 2,
    tile_height: int = DEFAULT_TILE_HEIGHT,
    max_height: int = MAX_PAGE_HEIGHT,
    timeout: int = 20000,
) -> PageCapture | None:
    """Screenshot `url` end to end at retina scale, plus its text and post-JS HTML.

    Best-effort: returns None on any browser failure. No Django ORM call happens inside
    the sync_playwright block, so the async-safety guard is not a concern.
    """
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(
                viewport={"width": width, "height": 900}, device_scale_factor=scale
            )
            try:
                try:
                    page.goto(url, wait_until="networkidle", timeout=timeout)
                except Exception:
                    # networkidle times out on slow third-party assets; shoot what loaded.
                    pass
                # Dismiss cookie/consent walls first — otherwise they cover the page and the
                # screenshot (and the design score, and the mockup input) is just the banner.
                _dismiss_consent(page)
                # Scroll the whole page to fire lazy-load, then let the newly requested
                # assets settle before shooting.
                _trigger_lazy_load(page)
                try:
                    page.wait_for_load_state("networkidle", timeout=5000)
                except Exception:
                    pass
                height = int(page.evaluate("document.documentElement.scrollHeight") or 900)
                truncated = height > max_height
                capture_height = min(height, max_height)
                # full_page is what actually scrolls the page; `clip` alone is confined to
                # the viewport, which silently yields just the first screen. Over-tall
                # pages are trimmed afterwards in PIL.
                png = page.screenshot(full_page=True)
                text = page.inner_text("body")
                html = page.content()
            finally:
                browser.close()
    except Exception:
        logger.exception("Page capture failed for %s", url)
        return None

    try:
        if truncated:
            png = _trim(png, max_height, scale)
        tiles = _slice_png(png, plan_tiles(capture_height, tile_height), scale)
    except Exception:
        # A capture without tiles is still worth keeping — the full PNG is the evidence.
        logger.exception("Tiling failed for %s", url)
        tiles = []

    return PageCapture(
        full_png=png,
        tiles=tiles,
        text=text,
        html=html,
        width=width,
        height=capture_height,
        truncated=truncated,
    )
