# AI Brand-Aware Mockup Generation (`ai_brand` tier)

## Problem

The generation stage (`apps/generation/`) builds a replacement-site mockup from three
hardcoded category templates. `build_context` feeds them only Google Maps fields (name,
phone, address, hours) — every "service", headline and tagline is a constant in
`render.py::CATEGORIES`. A dentist gets the generic "Checkups & cleaning / Cosmetic
dentistry / Same-day booking" list whether or not that is what they do.

The lead's existing website is fetched twice in the pipeline (`scraper/maps.py` for
emails, `apps/analysis/scoring.py` for heuristics) and screenshotted once
(`design_review.capture_screenshot`), but none of that content reaches generation. Logos
are never touched — the string `logo` does not appear in the codebase.

The mockup is the pitch. A prospect who opens it and sees someone else's copy and no
trace of their own brand has been given a reason to say no.

## Goal

A new generation tier, `ai_brand`, that produces a mockup grounded in the lead's actual
business: their logo, their photos, their services, in a design chosen to suit their
brand. One AI call per mockup. Deterministic rendering. Safe stub default so the
pipeline and test suite keep running with no API keys.

Secondary goal: analysis stops judging design on a cropped first screen and sees the
whole page, using the same capture code.

## Decisions (from brainstorming)

- **Deliverable**: LLM-authored design decision → HTML → Playwright PNG. Both artifacts
  kept: the page stays hosted at `/site/<token>/` for outreach links, the PNG is for
  email/SMS. Not a raw image-model render — image models cannot place a real logo or
  render legible text.
- **Site understanding is vision-first**: the model sees the existing site as a
  full-page screenshot cut into tiles, not as parsed HTML. No structural HTML parsing.
- **Assets come from the DOM**: logo and photos are downloaded as real files by URL.
  Cropping them out of the screenshot was rejected — blurry, wrong edges, baked-in text.
- **Design direction is chosen by the model from a curated catalog**, informed by the
  brand it just saw. Not a per-category constant, not free-form invention.
- **Rendering is deterministic**: the validated brief drives a Django template. The
  model never writes markup, so it cannot break the page, misplace an asset, or invent
  copy that was not in the brief.
- **Leads with no website** run the same pipeline minus capture and assets: brief is
  built from Maps data alone and the template renders photo-free (typography and colour
  blocks).
- **Design catalog is static repo data**, extracted from the `ui-ux-pro-max` skill at
  implementation time. The skill is a Claude Code skill and cannot be invoked from a
  Celery worker at runtime.

## Architecture

Four steps inside `generate_mockup`, of which exactly one calls an AI:

```
generate_mockup(lead, tier=ai_brand)
  |- 1. capture.py   full-page retina PNG -> tiles              no AI
  |- 2. assets.py    download logo + photo files from the DOM   no AI
  |- 3. brief.py     ONE call: tiles + asset previews + catalog -> DesignBrief
  |- 4. render       brief -> Django template -> HTML -> PNG    no AI
```

### 1. `apps/generation/capture.py` (shared with analysis)

```python
@dataclass
class PageCapture:
    full_png: bytes            # whole page, device_scale_factor=2
    tiles: list[bytes]         # top-to-bottom slices, 10% overlap
    text: str                  # page.inner_text("body")
    html: str                  # page.content(), post-JS — feeds assets.py
    width: int
    height: int                # captured height in CSS px, before clamping

def capture_page(url: str, *, width: int = 1440, scale: int = 2,
                 tile_height: int = 1800, max_height: int = 15000,
                 timeout: int = 20000) -> PageCapture | None:
```

Why tiles: a vision API downscales a submitted image so its long edge fits the model's
limit (~1568px for Claude). A 1440x9000 screenshot arrives ~250px wide and its text is
unreadable — which defeats the purpose. Tiles of 1440x1800 land at ~1254x1568, legible,
about 1.5k tokens each.

`max_height` clamps runaway pages (infinite scroll, broken layout) at 15000 CSS px.
Best-effort throughout: returns `None` on launch/navigation failure, same contract as
the existing `capture_screenshot`.

### 2. `apps/generation/assets.py`

```python
@dataclass
class AssetCandidate:
    source_url: str
    content: bytes
    kind: str                  # "logo" | "photo"
    width: int
    height: int

def collect_assets(url: str, html: str, *, max_photos: int = 10) -> list[AssetCandidate]:
```

Logo detection, first match wins: `og:image` → `link rel="icon"` with size >= 64px →
`img` whose src/alt/class contains `logo` → first `img` inside `header`.

Photo filter: drop images under 200px on either side, drop SVG/GIF, drop anything over
5 MB, cap at `max_photos` ordered by pixel area descending. Downloads run through
`SimpleWebLoader`'s session so timeouts and failures are already handled.

The `html` argument is Playwright's post-JS `page.content()` from step 1, so no second
fetch happens and lazy-loaded images are already resolved.

Each stored asset also gets a ~256px thumbnail — that is what goes to the model, and it
is what the dashboard shows.

### 3. `apps/generation/brief.py`

The single AI call. Follows the project's provider-adapter convention: `BriefClient`
base, `StubBriefClient` returning `None` (default), `AnthropicBriefClient`, factory on a
settings switch.

Prompt payload, in order:

1. Page tiles, top to bottom, labelled with their index.
2. Asset thumbnails, each labelled `asset:<id>`, so the model can reference one by id.
3. The page text dump — service names and prices come from here, not from pixels.
4. Contact facts from `Lead` (name, phone, address, hours, category). **Contact data
   always comes from Maps, never from the screenshot** — a misread digit in a phone
   number is worse than no phone number.
5. The design catalog (styles, palettes, font pairs) with ids and descriptions.
6. Instructions distilled from `ui-ux-pro-max`.

Response contract — strict JSON, validated before use:

```json
{
  "style_key": "editorial-minimal",
  "palette_key": "clinical-teal",
  "font_pair_key": "fraunces-inter",
  "rationale": "why this direction suits this brand",
  "sections": [
    {
      "type": "hero",
      "variant": "split",
      "heading": "...",
      "body": "...",
      "cta": "Book appointment",
      "assets": {"hero_side": 3}
    }
  ]
}
```

Validation, in `brief.py`, not in the client:

- Unknown `style_key`/`palette_key`/`font_pair_key` → fall back to the category default,
  record the substitution in the brief. A hallucinated palette id must not fail a job.
- Unknown section `type` or `variant` → drop that section.
- An `assets` id that does not exist, or is not allowed in that slot → drop the
  assignment; the section renders in its photo-free variant.
- Zero valid sections → the brief is marked `valid=False` and generation falls back to
  the tier-1 template renderer.

### 4. Rendering

`render_brief(brief) -> str` renders `templates/sites/brief_site.html`, which extends
the existing `base_site.html`. Palette and font pair are emitted into the existing
`palette` / `fonts` blocks as CSS variables — that mechanism already exists and is
already dark-mode aware. Sections render through per-type partials in
`templates/sites/sections/`.

Section vocabulary: `hero`, `services`, `gallery`, `about`, `testimonials`,
`hours_location`, `cta`, `contact`. Each has 2-3 layout variants.
Asset slots: `logo`, `hero_bg`, `hero_side`, `gallery`, `about_side`.

Every section partial has a photo-free rendering path. That path is not an error case:
it is the normal path for leads with no website.

The existing `render_html_to_png` produces the preview PNG, unchanged.

## Data model

All in `apps/generation/models.py`.

### `SiteContent` — raw material, one per lead, overwritten

`OneToOneField(Lead)`. Re-extraction replaces the row and deletes the old asset files.
History is deliberately not kept: this is input material, not evidence of a judgement
(unlike `SiteAnalysis`, which explains a score), and ten images per lead per run would
grow without bound.

Fields: `lead`, `source_url`, `screenshot` (full PNG), `tiles` (JSON list of media
paths), `text_dump`, `page_height`, `ok`, `error`, `created_at`, `updated_at`.

Homepage only, via `design_review.homepage_url()` — the same rule analysis already uses.
Subpages are not captured: each one costs another set of tiles, and the homepage is
where a business puts its brand, its best photos and its main services.

### `ExtractedAsset`

Fields: `content` (FK `SiteContent`, `related_name="assets"`), `source_url`, `file`,
`thumbnail`, `kind` (`logo`/`photo`), `width`, `height`, `area`, `bytes`, `created_at`.
`area` is stored rather than computed so the default ordering can be `-area` — biggest
images first, which is a decent proxy for "most likely to be a real photo".

No vision fields. Judgement about an asset lives in the brief that used it.

### `DesignBrief` — the AI's decision, history kept

`ForeignKey(Lead, related_name="briefs")`, ordering `-created_at`. History is kept here
because it is cheap (text only) and it is the artifact you read when a mockup comes out
wrong.

Fields: `lead`, `site_content` (FK, nullable), `style_key`, `palette_key`,
`font_pair_key`, `sections` (JSON, post-validation), `rationale`, `substitutions`
(JSON — what validation replaced and why), `model`, `raw_response`, `valid`,
`created_at`.

### `Mockup` — existing

Gains `brief` (FK `DesignBrief`, null=True, blank=True) so a hosted page can be traced
back to the decision that produced it. Old mockups keep a null brief.

### `design_catalog.py`

Static module-level dicts, no DB:

- `PALETTES` — id, name, mood, and the full CSS-variable set for light and dark.
- `FONT_PAIRS` — id, heading family, body family, Google Fonts URL, mood, fallback stack.
- `STYLES` — id, description, and structural knobs (radius scale, shadow depth, spacing
  scale, permitted section variants).
- `CATEGORY_DEFAULTS` — category key → (style, palette, font pair), used as the
  validation fallback.

Kept deliberately small: about 12 palettes, 8 font pairs, 5 styles. The whole catalog
must fit in the prompt and be reviewable by eye. A choice among 161 palettes is not a
better choice.

## Tiers

| Tier | Credits | Behaviour |
|---|---|---|
| `template` | 0 | Unchanged category template. Free fallback, always works offline. |
| `ai_brand` | 10 | This pipeline. |
| `ai_build` | 20 | Unchanged: LLM writes raw HTML. Still stubbed; out of scope here. |

`ai_image` is removed. It was never implemented — its client is a stub that always falls
through to a screenshot — and `ai_brand` occupies its place in the tier ladder. The
`GenerationTier` choice is dropped and existing rows carrying it are migrated to
`template` by a data migration.

Estimated cost per `ai_brand` mockup: ~6 tiles + ~10 thumbnails + catalog ≈ 17k input
tokens, ~2k output. Roughly $0.08 on Sonnet.

## Analysis change

`apps/analysis/design_review.py` switches from its own `capture_screenshot` to
`capture.capture_page`, and sends tiles instead of one clipped image. The 4000px clip
introduced with `MAX_SCREENSHOT_HEIGHT` goes away — it was scoring a page by its first
screen.

`SiteAnalysis` gains `tiles` (JSON list of media paths) next to the existing
`screenshot`, so the analysis page can show exactly what the model was given.
`homepage_url` behaviour is unchanged: design is still judged on the homepage.

## Error handling

Every step is best-effort and degrades to the next-best output rather than failing the
job. `generate_mockup` must always produce a `Mockup`.

| Failure | Result |
|---|---|
| No website on the lead | Skip capture and assets; brief from Maps data; photo-free render |
| Capture fails | Continue with assets + text if any; otherwise brief from Maps data |
| Asset download fails | That asset is absent; sections fall back to photo-free variants |
| No API key (stub client) | No brief; fall back to the tier-1 template renderer |
| AI call fails or returns unparseable JSON | Same as above; `raw_response` is stored |
| Brief validates to zero sections | `valid=False`; fall back to the tier-1 template renderer |
| PNG render fails | Mockup is saved without a preview, as today |

## Testing

Django test runner, no network, no API keys.

- `capture.py`: tiling arithmetic is a pure function (`plan_tiles(height, tile_height,
  overlap)`) tested directly — tile count, overlap, last-tile clamping, clamping at
  `max_height`. Playwright itself is not exercised in tests.
- `assets.py`: logo detection and photo filtering run against static HTML fixtures.
  Downloads are patched.
- `brief.py`: validation is the bulk of it — unknown keys substituted, bad section types
  dropped, bogus asset ids dropped, empty result marked invalid. Driven by a fake client
  returning canned JSON.
- `render`: brief → HTML asserts the chosen palette variables and font URL appear, that
  an assigned asset appears in its slot, and that a brief with no assets still renders
  every section.
- `generate_mockup`: with a stub brief client it must fall back to the template tier and
  still create a `Mockup` — the keyless path is the default path in CI.
- Existing generation tests keep passing unchanged.

## Out of scope

- `ai_build` (LLM-authored HTML) and the HTML sanitisation it needs.
- Pulling photos from the Google Maps listing for leads with no website.
- Multi-page mockups. One page, as today.
- Any change to outreach, upsell, or the scraper.
