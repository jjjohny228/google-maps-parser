# AI Visual Design Scoring

## Problem

The analysis stage scores a lead's existing website with cheap HTML heuristics
(`apps/analysis/scoring.py` → `Lead.site_score` / `Lead.site_issues`). Heuristics
catch technical gaps (no HTTPS, no viewport, stale markup) but say nothing about how
the site actually *looks* — the visual design quality that most matters when pitching
a replacement site. We want a second, independent evaluation: screenshot the live
site and have a vision AI rate its design.

## Goal

Add an AI visual design score alongside the existing heuristic score. The two are
**separate and independent** — new `design_*` fields sit next to the existing
`site_*` fields; neither overrides the other. Both are visible in the dashboard.

## Decisions (from brainstorming)

- **Relationship to heuristic**: both, separately. New fields, not a replacement.
- **Vision provider**: OpenAI GPT-4o vision (new adapter + `OPENAI_API_KEY`).
- **Screenshot**: desktop full-page PNG (single image).
- **Safe default**: no API key → stub client → design fields stay null. The whole
  pipeline and the test suite run keyless, matching the project's provider-adapter
  convention (base class + stub/no-op default + factory reading a settings switch).
- **Placement**: inline in the existing `analyze_lead` task (Approach A), best-effort
  like `score_website` — screenshot + AI are wrapped so a failure never breaks the
  heuristic path.

## Architecture

### New module: `apps/analysis/design_review.py`

Pure-ish module, unit-testable by injecting a fake vision client.

```python
@dataclass
class DesignReport:
    score: int | None          # 0-100, None if AI unavailable/failed
    notes: list[str]           # short design critique bullets (pitch material)
    summary: str               # one-line overall impression

def capture_screenshot(url: str, *, width: int = 1440, timeout: int = 15000) -> bytes | None:
    """Headless Playwright: goto(url), full-page desktop PNG. None on any failure."""

class VisionClient:
    def review(self, png: bytes, context: dict) -> DesignReport | None:
        return None

class StubVisionClient(VisionClient):
    """No-op default: signals no AI design review is available."""

class OpenAIVisionClient(VisionClient):
    """Posts the PNG to GPT-4o, parses a JSON {score, notes[], summary} response."""

def get_vision_client() -> VisionClient:
    if settings.DESIGN_REVIEW_PROVIDER.lower() == "openai":
        return OpenAIVisionClient()
    return StubVisionClient()

def review_design(url: str, context: dict | None = None) -> DesignReport | None:
    """capture_screenshot + get_vision_client().review. None if either step yields nothing."""
```

Details:
- **Screenshot**: reuses the headless-Playwright pattern from
  `apps/generation/screenshot.py`, but navigates to a live URL (`page.goto`,
  `wait_until="networkidle"` with a fallback like the existing code) instead of
  `set_content`. Full-page capture is **height-capped** (crop / max viewport height,
  e.g. 4000px) to bound vision token cost on very tall pages. No Django ORM runs
  inside the `sync_playwright` block, so the async-safety guard is not a concern here.
- **OpenAI call**: base64-encode the PNG as a `data:` image URL, send with a prompt
  that asks for **strict JSON only**: `{"score": 0-100, "notes": ["..."], "summary": "..."}`.
  Parse defensively (tolerate code fences / stray text); on HTTP error, missing key,
  or unparseable output → return `None` and log a warning. Uses `requests` (already a
  dependency), no new SDK.
- **Prompt intent**: rate visual design quality of a small local-business site —
  layout, typography, color, imagery, modernity, trustworthiness, mobile-readiness as
  visible. Low score = dated/ugly = strong candidate for a replacement pitch. `notes`
  are pitch-ready bullets; `summary` is one line.

### Model changes: `apps/leads/models.py`

New fields on `Lead`:
- `design_score` — `PositiveSmallIntegerField(null=True, blank=True)`
- `design_notes` — JSON list, `default=list`
- `design_summary` — `TextField(blank=True, default="")`

Plus a migration. These are additive; existing `site_score`/`site_issues` unchanged.

### Task wiring: `apps/analysis/tasks.py`

In `analyze_lead`, after the heuristic block, when `has_website` is true:

```python
report = review_design(normalized, context={"name": lead.name, "category": lead.place_type})
if report is not None:
    lead.design_score = report.score
    lead.design_notes = report.notes
    lead.design_summary = report.summary
```

Add the three fields to the `save(update_fields=[...])` list. When `review_design`
returns `None` (stub client, no key, screenshot failed, or AI failed), the design
fields are left at their defaults (null / empty) and the heuristic result is untouched.
The no-website branch leaves design fields null as well.

### Settings & env

`config/settings.py` (env-driven via django-environ), added to `.env.example`:
- `OPENAI_API_KEY` — default `""`.
- `DESIGN_REVIEW_PROVIDER` — default `"stub"`; `"openai"` activates the real client.
- `DESIGN_REVIEW_MODEL` — default `"gpt-4o"`.

Guard: even with `DESIGN_REVIEW_PROVIDER=openai`, a missing `OPENAI_API_KEY` makes
`OpenAIVisionClient.review` log and return `None` (same shape as `AnthropicLLMClient`).

## Data flow

```
analyze_lead(lead_id)
  → normalize url
  → score_website(url)              # existing heuristic → site_score / site_issues
  → review_design(url, context)     # NEW, best-effort
        → capture_screenshot(url)   # headless Playwright full-page PNG
        → get_vision_client().review(png, context)   # OpenAI GPT-4o or stub(None)
  → lead.save(site_* AND design_*)
```

## Error handling

Every external step degrades to `None`, never raises out of `review_design`:
- Screenshot: browser launch / navigation / timeout failure → `None` (logged).
- Vision: no key, non-200, unparseable JSON, network error → `None` (logged).
- `analyze_lead` only writes design fields when `report is not None`; the heuristic
  path is independent and always runs.

## Testing

Django test runner, keyless (no network, no browser):
- `design_review`: injecting a fake `VisionClient` that returns a fixed `DesignReport`
  → `review_design` returns it (with `capture_screenshot` monkeypatched to return
  sample bytes). Fake client returning `None` → `review_design` returns `None`.
- `OpenAIVisionClient`: with `OPENAI_API_KEY` unset → `review` returns `None`.
  With a mocked HTTP response (valid JSON, and a malformed/fenced one) → parses / fails
  gracefully.
- `analyze_lead`: with `review_design` patched to return a report → lead gets
  `design_score`/`design_notes`/`design_summary`; patched to return `None` → design
  fields stay null and `site_score` still set. Default (stub) path leaves design null.
- `capture_screenshot` itself is not unit-tested (needs a real browser/network); it is
  mocked everywhere and exercised manually.

## Out of scope

- Mobile screenshot / multi-viewport (desktop full-page only for now).
- A separate `review_design` Celery stage (kept inline in `analyze_lead`).
- Dashboard UI changes beyond surfacing the new fields via the existing serializer.
- Backfilling design scores for already-analyzed leads.
