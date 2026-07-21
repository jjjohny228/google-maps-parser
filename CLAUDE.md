# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Django platform that turns a Google Maps scraper into a website-sales pipeline:
**scrape businesses → analyze their site → generate a replacement-site mockup → reach out (email/SMS/voice) → upsell (AI bots, SEO, GA4)**. Started as a standalone CLI scraper (still runnable); the platform wraps it.

Milestone history and remaining work: `todo.md`. Full design/rationale: `~/.claude/plans/senior-python-mighty-deer.md`.

## Commands

**Packages are managed by uv** (`pyproject.toml` + `uv.lock`); uv owns `.venv/`. Run Python via `uv run`.

```bash
uv sync                                    # install/refresh deps (incl. dev group: ruff)
uv run python manage.py migrate
uv run python manage.py runserver          # admin at /admin (no custom dashboard yet)
uv run python manage.py createsuperuser
uv run playwright install chromium         # once, for scraping + screenshots

# Tests (Django test runner)
uv run python manage.py test                # whole suite
uv run python manage.py test apps.analysis  # one app
uv run python manage.py test apps.generation.tests.RenderTests.test_universal_fallback  # one test

uv run python manage.py check               # system check
uv run celery -A config worker -l info      # background worker (needs Redis)

# Lint / format (ruff; config in pyproject.toml [tool.ruff])
uv run ruff check .                          # lint
uv run ruff check --fix .                    # lint + autofix
uv run ruff format .                         # format

# Standalone scraper CLI (unchanged legacy interface)
uv run python main.py -s "dentist berlin" -t 20 -o out.csv
```

Python 3.14, Django 5.2. Backend lint/format = **ruff**.

## Frontend

React app lives in `frontend/` (Vite + React + TypeScript). Linter/formatter = **Biome**.

```bash
cd frontend
npm install
npm run dev                                  # Vite dev server
npm run lint                                  # biome check
npm run format                                # biome format --write
```

## Architecture

Django project `config/` + apps under `apps/`. The pipeline is a chain of Celery tasks; each app owns one pipeline stage and its models live where the stage runs.

**Stage flow (task → model effect):**
1. `apps/scraping/tasks.py::run_campaign_scrape` — wraps the Playwright scraper, streams `Lead` rows.
2. `apps/analysis/tasks.py::analyze_lead` — scores the lead's existing site → `Lead.site_score` + `Lead.site_issues` (+ `Lead.design_*`), and records the full evidence as a `SiteAnalysis` row.
3. `apps/generation/tasks.py::generate_mockup` — renders a replacement-site `Mockup`, hosted at `/site/<token>/`.
4. `apps/outreach/tasks.py` — `send_offer` (email) / `send_sms` / `place_call`, routed by `outreach_lead`.
5. `apps/upsell/` — injects real deliverables (schema/GA4/chat) into a mockup + offer catalog.

**`scraper/` package** (was `main.py` + `web_loader.py`): reusable, Django-independent. `scrape_places(query, total, on_place=...)` drives Google Maps via Playwright; the `on_place` callback is how the Celery task streams each `Place` into the DB instead of writing CSV. `Lead.from_place()` (in `apps/leads/models.py`) is the mapping boundary — the scraper's `Place` dataclass fields become `Lead` columns there. `SimpleWebLoader` (fetch/parse/link-extract) is reused by analysis via its `fetch_raw`/`load_url_with_links`.

### The provider-adapter pattern (important)

Every external service (email, SMS, voice, LLM, image) is behind an adapter with a **safe no-op default**, so the whole pipeline runs and tests without any API keys or sending anything:

- Email: `apps/outreach/providers.py` — `ConsoleEmailProvider` (default) vs `MailgunEmailProvider`.
- SMS/voice: `apps/outreach/telephony.py` — `Console*` defaults vs `TwilioSmsProvider` / `LiveKitVoiceProvider` (LiveKit is a documented stub; the realtime agent is a separate worker not in this repo).
- Generation AI tiers: `apps/generation/ai.py` — `Stub*` clients return `None`, so `generate_mockup` falls back to the tier-1 template renderer / Playwright screenshot.

`OUTREACH_DRY_RUN` (default `True`) forces the console providers regardless of `EMAIL_PROVIDER`/`SMS_PROVIDER`/`VOICE_PROVIDER` — **nothing is actually sent until it's `0` AND a real provider is configured.** When adding a new external integration, follow this pattern: base class + console/stub default + factory reading a settings switch, guarded by the dry-run flag.

### Analysis (two stages, both persisted)

`analyze_lead` runs two independent stages and stores one `SiteAnalysis` row per run
(`apps/analysis/models.py`) — history, not overwrite:

- Stage 1, `scoring.py` — HTML heuristics. Besides `score`/`issues`, `SiteReport.checks` carries a
  per-check breakdown (key/label/weight/earned/passed/issue) — that's what explains the number on
  the dashboard. Add a check → add it to `WEIGHTS` **and** `CHECK_LABELS`.
- Stage 2, `design_review.py` — AI visual review, always judged on the **homepage**
  (`homepage_url()` strips path/query, since `Lead.website` often points at a deep link) and on
  the **whole page**: `apps.generation.capture.capture_page` shoots it end to end and slices it
  into tiles, all of which go to the model. The full PNG lands on `SiteAnalysis.screenshot` and
  the tile paths on `SiteAnalysis.tiles` (MEDIA_ROOT) even when the AI half is unavailable, so
  the score can always be traced back to what was actually seen.

`Lead.site_score`/`Lead.design_score` stay as denormalized "latest" values for the leads table.
Read the runs via `/api/leads/<id>/analyses/` or `/api/analyses/?lead=`; the dashboard renders them
at `/leads/:leadId/analysis`.

### Generation (mockups)

Tiers, credits in `Mockup.TIER_CREDITS`: `template` (0), `ai_brand` (10), `ai_build` (20).
`Mockup.public_token` gives each a public URL served by
`apps/generation/views.py::public_site` — the landing target for SMS/email links.

**`template`** — one template per business category, name/contact swapped in. See
`render.py::detect_category` (keyword match on `Lead.place_type`, falls back to
`universal`). Templates in `templates/sites/` extend `base_site.html`, overriding only the
`fonts`/`palette` blocks. All copy is constant — this tier knows nothing about the lead's
real business. It is the fallback every other tier degrades into.

**`ai_brand`** — brand-aware rebuild, four steps and exactly one AI call:

1. `capture.py` — full-page retina screenshot of the lead's homepage, sliced into
   overlapping tiles. Tiles exist because a vision API downscales one tall image until its
   text is unreadable. `plan_tiles` is pure and is where the arithmetic is tested.
   Analysis uses this same module.
2. `assets.py` — downloads the real logo and photo *files* by URL from the captured
   post-JS HTML. A screenshot cannot supply usable assets, only pixels.
3. `brief.py` — the one model call: page tiles + asset thumbnails + text dump + verified
   Maps contact facts + `design_catalog.py` → a strict-JSON `DesignBrief`. `validate()`
   forces the reply into something renderable (unknown palette → category default,
   unknown section type → dropped) and records every correction in `substitutions`.
4. `brief_render.py` — renders the brief through `templates/sites/brief_site.html` and its
   section partials (`templates/sites/sections/*`). **The model never writes markup**, so a
   weak brief yields a plain page, never a broken one. Every section has a photo-free
   variant, which is also the normal path for leads with no website.

The rendered page is one editorial theme (cream/charcoal neutral base, refined type,
sticky nav, numbered service cards, section labels) modelled on the `copy-site-test`
reference. Section types: `hero`, `about`, `services`, `team` (staff cards, monogram
fallback), `gallery`, `reviews` (the lead's **real** Google rating only — never fabricated
quotes), `hours_location`, `contact`, `cta`. Add a section type → add it to
`SECTION_VARIANTS`, `SECTION_SLOTS` (catalog) and `SECTION_TEMPLATES` (brief_render), and
write the partial.

The **palette comes from the lead's own site**: `palette.py` extracts a brand accent from
the logo (then the screenshot) with Pillow and sits it on the fixed editorial neutral base;
a monochrome source falls back to the editorial default. Stored on `DesignBrief.colors` and
used in place of the catalog palette. `design_catalog.py` (12 palettes, 8 font pairings, 5
styles, distilled from the `ui-ux-pro-max` skill) still supplies fonts/styles and the
template-tier palettes.

Copy language follows the business's **country** (`apps/leads/geo.py` maps the address's
country → language); the brief prompt writes all copy in it and `DesignBrief.lang` drives
the field labels. Same detection localises the outreach email (`apps/outreach/ai.py`).

### Config & data

- Settings are env-driven via `django-environ` (`.env`, see `.env.example`). The backend is **PostgreSQL-only**; set `DATABASE_URL` for local/dev/prod.
- Celery app is `config/celery.py`, exposed as `config.celery_app`; broker/backend are Redis by default. `CELERY_TASK_ALWAYS_EAGER=1` runs tasks inline (used in some manual checks; tests call tasks directly).
- `Lead.status` and `Campaign.Status` are `TextChoices` enums that track pipeline position (scraped → analyzed → generated → contacted → …). Tasks advance them.

## Conventions & gotchas

- Playwright is shared between scraping (`SCRAPER_HEADLESS` env, non-headless by default for local Maps) and screenshotting (`apps/generation/screenshot.py`, always headless). Don't reintroduce the old hardcoded Chrome path — browser path is env-driven now.
- The legacy `save_places_to_csv` dropped constant columns, making CSV schema non-deterministic; the DB schema is fixed, so don't port that heuristic.
- Compliance is a hard prerequisite before real outreach (GDPR/UWG — target data is EU/Berlin). Keep outreach dry-run unless explicitly told otherwise.
- On the default branch, branch before committing. Platform work lives on `feature/website-sales-platform`.
