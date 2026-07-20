# TODO — website-sales platform

Status: milestones M0–M6 coded, committed on `feature/website-sales-platform`, 32 tests pass.
Everything external is behind an adapter with a safe dry-run/stub default. This file tracks
what's left to make it fully live and production-ready.

Plan: `~/.claude/plans/senior-python-mighty-deer.md`

---

## 1. Finish the stubs (make external calls real)

- [ ] **LiveKit voice agent** — implement `LiveKitVoiceProvider.start_call` (SIP dispatch) in
      `apps/outreach/telephony.py`. Build the separate LiveKit Agents worker process
      (STT→LLM→TTS) that runs the call, follows `build_call_script`, and captures the email /
      SMS consent back into `OutreachAttempt`. Needs LiveKit account + SIP trunk (Telnyx/Twilio).
- [ ] **AI full build (`ai_build`)** — verify `AnthropicLLMClient.generate_site_html`
      (`apps/generation/ai.py`) with a real `ANTHROPIC_API_KEY`; improve prompt with the
      `ui-ux-pro-max` design system per category. Sanitize/validate returned HTML before hosting.
- [x] **Brand-aware mockup (`ai_brand`)** — replaces the never-implemented `ai_image` tier.
      Tiled full-page capture + real logo/photo files + curated design catalogue → one LLM
      call returning a validated `DesignBrief` → deterministic Django render. Spec:
      `docs/superpowers/specs/2026-07-20-ai-brand-mockup-design.md`. Needs `ANTHROPIC_API_KEY`
      + `GENERATION_LLM_PROVIDER=anthropic` to do anything beyond the template fallback.
- [ ] **Twilio SMS** — live test `TwilioSmsProvider` end-to-end with a real number.

## 2. Go-live config (no code, just credentials + flip flags)

- [ ] Mailgun: set `MAILGUN_API_KEY`/`MAILGUN_DOMAIN`, `EMAIL_PROVIDER=mailgun`, `OUTREACH_DRY_RUN=0`.
- [ ] Sending domain: SPF + DKIM + DMARC records; separate subdomain; domain warm-up.
- [ ] Set `PLATFORM_BASE_URL` to the real public host (mockup + unsubscribe links).
- [ ] Real `OUTREACH_FROM_*` + physical address (CAN-SPAM).
- [ ] Email verification (MX/syntax) before send; wire bounce/complaint webhooks → `Suppression`.

## 3. Platform / UX (beyond numbered milestones)

- [x] DRF API (`apps/api`) + React dashboard (`frontend/`): create campaigns, per-campaign
      pipeline buttons (scrape/analyze/generate/outreach), lead table with scores + mockup links.
- [ ] **API auth**: viewsets are `AllowAny` (localhost scaffold). Add session/token auth + CSRF,
      and cross-origin/session handling for the Vite dev origin, before exposing beyond localhost.
- [ ] Dashboard depth: outreach-attempt view, per-lead actions, campaign settings/secrets editing,
      live status polling (currently manual "refresh").
- [ ] Auth beyond superuser if it ever goes multi-user (currently solo).

## 4. Pipeline hardening

- [ ] celery-beat drip scheduling + daily-limit enforcement over time (not just per-batch cap).
- [ ] Scraper robustness: obfuscated Google CSS selectors are fragile; add proxy/rate-limit support.
- [ ] Thread `place_url` through `scrape_places` on_place so leads dedupe by URL, not name+address.
- [x] M2 analysis: store extracted site content (screenshot/tiles/text/assets) for mockups — `SiteContent` + `ExtractedAsset`.
- [ ] Open-graph / more site templates; more categories beyond restaurant/dental/universal.
- [ ] **Geolocation → mockup map.** Coordinates are already in the Maps listing URL
      (`.../@<lat>,<lng>,<zoom>z/...`) the scraper opens — parse `@lat,lng` in
      `scraper/maps.py`, add `latitude`/`longitude` to the `Place` dataclass and to `Lead`
      (via `Lead.from_place`), then surface it in the `hours_location` section. A rendered
      map (Google Static Maps image or Maps Embed iframe) needs a Google Maps API key +
      billing; a keyless "Open in Google Maps" link is the fallback if we skip that.
- [ ] Track opens/clicks/replies → update `OutreachAttempt` status (webhooks).

## 5. Compliance (blocker before ANY real outreach)

- [ ] Legal review: GDPR + German UWG for cold email/calls (target data is Berlin/EU).
      Establish legal basis, opt-out, suppression, calling-hours rules. Do not send at scale first.

## 6. Housekeeping

- [ ] Decide: merge the feature branch to `main` / open PR.
- [ ] Add Postgres for prod (`DATABASE_URL`); `psycopg[binary]` already in pyproject deps.
- [ ] README: document the platform (setup, run worker, env vars) — currently scraper-only.
- [ ] Wire ruff + biome into CI / pre-commit.
