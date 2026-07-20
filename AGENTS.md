# AGENTS.md

This file provides guidance to Codex (Codex.ai/code) when working with code in this repository.

## What this is

A Django platform that turns a Google Maps scraper into a website-sales pipeline:
**scrape businesses → analyze their site → generate a replacement-site mockup → reach out (email/SMS/voice) → upsell (AI bots, SEO, GA4)**. Started as a standalone CLI scraper (still runnable); the platform wraps it.

Milestone history and remaining work: `todo.md`. Full design/rationale: `~/.Codex/plans/senior-python-mighty-deer.md`.

## Commands

**Packages are managed by uv** (`pyproject.toml` + `uv.lock`); uv owns `.venv/`. Run Python via `uv run`.

```bash
uv sync                                    # install/refresh deps (incl. dev group: ruff)
cd backend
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
cd ..
uv run ruff check .                          # lint
uv run ruff check --fix .                    # lint + autofix
uv run ruff format .                         # format

# Standalone scraper CLI (unchanged legacy interface)
cd backend
uv run python main.py -s "dentist berlin" -t 20 -o ../out.csv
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

The Python backend lives under `backend/`. Django config is in `backend/config/`, apps are
under `backend/apps/`, reusable scraping code is in `backend/scraper/`, and templates are in
`backend/templates/`. The pipeline is a chain of Celery tasks; each app owns one pipeline
stage and its models live where the stage runs.

**Stage flow (task → model effect):**
1. `apps/scraping/tasks.py::run_campaign_scrape` — wraps the Playwright scraper, streams `Lead` rows.
2. `apps/analysis/tasks.py::analyze_lead` — scores the lead's existing site → `Lead.site_score` + `Lead.site_issues`.
3. `apps/generation/tasks.py::generate_mockup` — renders a replacement-site `Mockup`, hosted at `/site/<token>/`.
4. `apps/outreach/tasks.py` — `send_offer` (email) / `send_sms` / `place_call`, routed by `outreach_lead`.
5. `apps/upsell/` — injects real deliverables (schema/GA4/chat) into a mockup + offer catalog.

**`backend/scraper/` package** (was `main.py` + `web_loader.py`): reusable, Django-independent. `scrape_places(query, total, on_place=...)` drives Google Maps via Playwright; the `on_place` callback is how the Celery task streams each `Place` into the DB instead of writing CSV. `Lead.from_place()` (in `apps/leads/models.py`) is the mapping boundary — the scraper's `Place` dataclass fields become `Lead` columns there. `SimpleWebLoader` (fetch/parse/link-extract) is reused by analysis via its `fetch_raw`/`load_url_with_links`.

### The provider-adapter pattern (important)

Every external service (email, SMS, voice, LLM, image) is behind an adapter with a **safe no-op default**, so the whole pipeline runs and tests without any API keys or sending anything:

- Email: `apps/outreach/providers.py` — `ConsoleEmailProvider` (default) vs `MailgunEmailProvider`.
- SMS/voice: `apps/outreach/telephony.py` — `Console*` defaults vs `TwilioSmsProvider` / `LiveKitVoiceProvider` (LiveKit is a documented stub; the realtime agent is a separate worker not in this repo).
- Generation AI tiers: `apps/generation/ai.py` — `Stub*` clients return `None`, so `generate_mockup` falls back to the tier-1 template renderer / Playwright screenshot.

`OUTREACH_DRY_RUN` (default `True`) forces the console providers regardless of `EMAIL_PROVIDER`/`SMS_PROVIDER`/`VOICE_PROVIDER` — **nothing is actually sent until it's `0` AND a real provider is configured.** When adding a new external integration, follow this pattern: base class + console/stub default + factory reading a settings switch, guarded by the dry-run flag.

### Generation (mockups)

One template per business category, name/contact swapped in — see `apps/generation/render.py::detect_category` (keyword match on `Lead.place_type`, falls back to `universal`). Templates in `templates/sites/` extend `base_site.html`, overriding only the `fonts`/`palette` blocks (design direction came from the `ui-ux-pro-max` skill). `Mockup.public_token` gives each a public URL served by `apps/generation/views.py::public_site` — this is the landing target for SMS/email links. Tiers: `template` (0 credits), `ai_image`, `ai_build` (credits in `Mockup.TIER_CREDITS`).

### Config & data

- Settings are env-driven via `django-environ` (`.env`, see `.env.example`). The backend is **PostgreSQL-only**; set `DATABASE_URL` for local/dev/prod.
- Celery app is `config/celery.py`, exposed as `config.celery_app`; broker/backend are Redis by default. `CELERY_TASK_ALWAYS_EAGER=1` runs tasks inline (used in some manual checks; tests call tasks directly).
- `Lead.status` and `Campaign.Status` are `TextChoices` enums that track pipeline position (scraped → analyzed → generated → contacted → …). Tasks advance them.

## Conventions & gotchas

- Playwright is shared between scraping (`SCRAPER_HEADLESS` env, non-headless by default for local Maps) and screenshotting (`apps/generation/screenshot.py`, always headless). Don't reintroduce the old hardcoded Chrome path — browser path is env-driven now.
- The legacy `save_places_to_csv` dropped constant columns, making CSV schema non-deterministic; the DB schema is fixed, so don't port that heuristic.
- Compliance is a hard prerequisite before real outreach (GDPR/UWG — target data is EU/Berlin). Keep outreach dry-run unless explicitly told otherwise.
- On the default branch, branch before committing. Platform work lives on `feature/website-sales-platform`.
