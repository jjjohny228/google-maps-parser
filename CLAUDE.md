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
uv run python manage.py test apps.generation.tests.GenerateMockupTaskTests  # one class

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
3. `apps/generation/tasks.py::generate_mockup` — generates a replacement-site `Mockup` **image**, hosted at `/site/<token>/`.
4. `apps/outreach/tasks.py` — `send_offer` (email) / `send_sms` / `place_call`, routed by `outreach_lead`.
5. `apps/upsell/` — offer catalog (its HTML-injection enhancements are dormant now that mockups are images).

**`scraper/` package** (was `main.py` + `web_loader.py`): reusable, Django-independent. `scrape_places(query, total, on_place=...)` drives Google Maps via Playwright; the `on_place` callback is how the Celery task streams each `Place` into the DB instead of writing CSV. `Lead.from_place()` (in `apps/leads/models.py`) is the mapping boundary — the scraper's `Place` dataclass fields become `Lead` columns there. `SimpleWebLoader` (fetch/parse/link-extract) is reused by analysis via its `fetch_raw`/`load_url_with_links`.

### The provider-adapter pattern (important)

Every external service (email, SMS, voice, LLM, image) is behind an adapter with a **safe no-op default**, so the whole pipeline runs and tests without any API keys or sending anything:

- Email: `apps/outreach/providers.py` — `ConsoleEmailProvider` (default) vs `MailgunEmailProvider`.
- SMS/voice: `apps/outreach/telephony.py` — `Console*` defaults vs `TwilioSmsProvider` / `LiveKitVoiceProvider` (LiveKit is a documented stub; the realtime agent is a separate worker not in this repo).
- Generation: `apps/generation/promptgen.py` + `imagegen.py` — `Stub*` clients return `None`, so with no keys `generate_mockup` produces no image and the `Mockup` stays `pending`.

**All LLM calls go through LangChain (OpenAI only).** `apps/generation/llm.py::invoke_text` is the single entry point — it builds a `ChatOpenAI` on `OPENAI_MODEL` and returns None when `OPENAI_API_KEY` is unset. The three LLM callers (`promptgen.py`, `outreach/ai.py`, `analysis/design_review.py`) all use it and pass LangChain messages (including vision content blocks); tests patch `invoke_text` in the caller's module. There is no provider switch — the project is OpenAI-only.

`OUTREACH_DRY_RUN` (default `True`) forces the console providers regardless of `EMAIL_PROVIDER`/`SMS_PROVIDER`/`VOICE_PROVIDER` — **nothing is actually sent until it's `0` AND a real provider is configured.** When adding a new external integration, follow this pattern: base class + console/stub default + factory reading a settings switch, guarded by the dry-run flag.

### Analysis (two stages, both persisted)

`analyze_lead` runs two independent stages and stores one `SiteAnalysis` row per run
(`apps/analysis/models.py`) — history, not overwrite:

- Stage 1, `scoring.py` — HTML heuristics. **Each check is worth 1 point; the score is the
  count of checks passed, out of `TOTAL_CHECKS` (11)** — the dashboard reads it as "N/11".
  `SiteReport.checks` carries a per-check breakdown (key/label/weight/earned/passed/issue).
  Add a check → add it to `WEIGHTS` (weight `1`) **and** `CHECK_LABELS`.
- Stage 2, `design_review.py` — AI visual review, always judged on the **homepage**
  (`homepage_url()` strips path/query, since `Lead.website` often points at a deep link) and on
  the **whole page**: `apps.generation.capture.capture_page` shoots it end to end and slices it
  into tiles, all of which go to the model in memory. The full PNG is uploaded to **R2** and its
  public URL kept on `SiteAnalysis.screenshot_url` (tiles are not persisted) — nothing is stored
  locally. That URL is what the dashboard shows AND what the generation step feeds to OpenAI and
  kie, so the score always traces back to what was seen.

**Skip already-good sites:** after both stages, `analyze_lead` marks a lead `Lead.Status.SKIPPED`
(instead of `ANALYZED`) when its existing site is already good — heuristics ≥ `ANALYSIS_SKIP_SITE_MIN`
(default 9/11) **and** design score ≥ `ANALYSIS_SKIP_DESIGN_MIN` (default 70). No design score (no
key) => never skipped. Skipped leads drop out of the campaign-level generate/outreach (which filter
`status=ANALYZED`) but can still be forced via the per-lead selection actions.

`Lead.site_score`/`Lead.design_score` stay as denormalized "latest" values for the leads table
(`site_score` is now 0–11, `design_score` still 0–100). Read the runs via `/api/leads/<id>/analyses/`
or `/api/analyses/?lead=`; the dashboard renders them at `/leads/:leadId/analysis`. Leads can be
deleted via `DELETE /api/leads/<id>/` (bulk delete of the selected rows on the dashboard).

### Generation (image mockups)

The mockup is a **generated image**, not code — there are no tiers and no HTML templates.
`generate_mockup(lead_id)` (`tasks.py`) runs two AI steps behind safe no-op stubs and
stores one `Mockup` per run; `Mockup.public_token` gives it a public URL served by
`views.py::public_site` (renders the image full-page) — the landing target for SMS/email.

1. **Prompt** — `promptgen.py`: an OpenAI vision model (`OPENAI_MODEL`, default `gpt-5.4`,
   via LangChain) is shown the lead's most recent analysis screenshot (`SiteAnalysis.screenshot`,
   captured in the analysis stage) plus the verified Maps facts and the target language, and
   writes a full art-direction prompt for a premium replacement homepage. To avoid every site
   looking the same, `build_prompt` first picks a concrete design system (style + exact palette
   hexes + font pair + section order) from the **vendored `ui-ux-pro-max` catalog**
   (`apps/generation/uiux/`, the skill's CSV data + stdlib BM25 search, since the skill itself
   can't run in a worker) via `recommend(trade)`, and injects it so different trades render
   distinctly. `build_prompt` appends a mandatory `CANVAS & OVERFLOW RULE` (9:16, tall pages
   continue in side-by-side columns) verbatim. Stored on `Mockup.prompt`.
2. **Image** — `imagegen.py`: kie.ai's Nano Banana 2 (`KIE_IMAGE_MODEL`) renders the prompt.
   `createTask` → poll `recordInfo` until `success`, then download the result. Aspect/res
   from `KIE_IMAGE_ASPECT`/`KIE_IMAGE_RESOLUTION` (9:16, 2K). The finished image is uploaded to
   **R2** and its public URL kept on `Mockup.image_url`.

**Storage is R2, not local** (`storage.py`, no `django-storages` — manual boto3 upload). The
analysis screenshot already lives in R2, so its URL is passed straight to OpenAI (vision reads
by URL) and to kie (`image_input`) — no download, no local temp. The kie result is downloaded
once and re-uploaded to R2 (`Mockup.image_url`) so the emailed preview link never depends on
kie's CDN. `public_site` serves `<img src=image_url>`. The outreach email inlines the mockup as
a CID attachment on a real send (`build_offer_email(inline=True)` → `storage.download` → provider
`inline_images`); the dashboard preview hotlinks the R2 URL. With R2 unconfigured, uploads no-op
and the mockup ends `failed`.

Copy language follows the business's **country** (`apps/leads/geo.py` maps the address's
country → language); the prompt writer writes all on-page copy in it. Same detection
localises the outreach email (`apps/outreach/ai.py`).

No API key => the stub clients no-op, `Mockup.status` stays `pending`, and no image is
produced. `capture.py` (full-page screenshot + tiling) is now used only by analysis.
`Mockup.status` is `pending` | `ready` | `failed`.

### Config & data

- Settings are env-driven via `django-environ` (`.env`, see `.env.example`). The backend is **PostgreSQL-only**; set `DATABASE_URL` for local/dev/prod.
- Celery app is `config/celery.py`, exposed as `config.celery_app`; broker/backend are Redis by default. `CELERY_TASK_ALWAYS_EAGER=1` runs tasks inline (used in some manual checks; tests call tasks directly).
- `Lead.status` and `Campaign.Status` are `TextChoices` enums that track pipeline position (scraped → analyzed → generated → contacted → …). Tasks advance them.

## Conventions & gotchas

- Playwright is shared between scraping (`SCRAPER_HEADLESS` env, non-headless by default for local Maps) and screenshotting (`apps/generation/screenshot.py`, always headless). Don't reintroduce the old hardcoded Chrome path — browser path is env-driven now.
- The legacy `save_places_to_csv` dropped constant columns, making CSV schema non-deterministic; the DB schema is fixed, so don't port that heuristic.
- Compliance is a hard prerequisite before real outreach (GDPR/UWG — target data is EU/Berlin). Keep outreach dry-run unless explicitly told otherwise.
- On the default branch, branch before committing. Platform work lives on `feature/website-sales-platform`.
