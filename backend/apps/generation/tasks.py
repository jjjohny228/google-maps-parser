"""Celery task: generate a mockup for a lead (plan stage 3 / milestones M3 + M6).

Tier 1 (template) is the default and always works offline. AI tiers use the ai.py clients and
transparently fall back to the template / Playwright screenshot when no provider is configured.
Optional upsell enhancements (SEO schema, GA4, chat widget) can be injected on the way out.
"""

import logging

from celery import shared_task
from django.conf import settings

from apps.campaigns.models import GenerationTier
from apps.generation.ai import get_llm_client
from apps.generation.brief import build_brief
from apps.generation.brief_render import render_brief
from apps.generation.extract import extract_site_content
from apps.generation.models import TIER_CREDITS, DesignBrief, Mockup
from apps.generation.palette import build_palette, extract_accent
from apps.generation.render import build_context, detect_category, render_mockup_html
from apps.generation.screenshot import render_html_to_png
from apps.leads.geo import detect_country_language
from apps.leads.models import Lead
from apps.upsell.enhancements import apply_enhancements

logger = logging.getLogger(__name__)


def _read_tiles(content) -> list[bytes]:
    """Load the stored tiles back off disk for the model call."""
    tiles: list[bytes] = []
    storage = content.screenshot.storage
    for path in content.tiles or []:
        try:
            with storage.open(path, "rb") as fh:
                tiles.append(fh.read())
        except Exception:
            logger.warning("Tile missing: %s", path)
    return tiles


def _abs_media(url: str) -> str:
    """Absolute URL for a media file.

    The mockup HTML is screenshotted via Playwright `set_content`, which has no base URL,
    so a relative `/media/...` src resolves against nothing and the image (e.g. the logo)
    renders broken — and that break gets baked into the preview PNG and the offer email.
    Absolute URLs load in both the screenshot render and the Django-hosted public page.
    """
    if not url or url.startswith(("http://", "https://")):
        return url
    return f"{settings.PLATFORM_BASE_URL.rstrip('/')}{url}"


def _brief_payload(lead, content) -> tuple[dict, dict[int, str], str]:
    """Assemble the model payload plus the id→url maps the renderer will need."""
    assets_payload: list[dict] = []
    asset_urls: dict[int, str] = {}
    logo_url = ""

    if content is not None:
        for asset in content.assets.all():
            # Only assets whose file is actually present reach the page: a logo we failed
            # to fetch (or whose file was later cleared) is dropped, never rendered as a
            # broken image on the site or in the offer email screenshot.
            if not asset.file or not asset.file.storage.exists(asset.file.name):
                continue
            asset_urls[asset.id] = _abs_media(asset.file.url)
            if asset.kind == "logo" and not logo_url:
                logo_url = _abs_media(asset.file.url)
            entry = {"id": asset.id, "kind": asset.kind}
            if asset.thumbnail:
                try:
                    with asset.thumbnail.open("rb") as fh:
                        entry["thumbnail"] = fh.read()
                except Exception:
                    logger.warning("Thumbnail missing for asset %s", asset.id)
            assets_payload.append(entry)

    payload = {
        "tiles": _read_tiles(content) if content is not None else [],
        "assets": assets_payload,
        "text_dump": content.text_dump if content is not None else "",
        "lead": {
            "name": lead.name,
            "place_type": lead.place_type,
            "address": lead.address,
            "phone": lead.phone_number,
            "hours": lead.opens_at,
            "reviews_average": lead.reviews_average,
            "reviews_count": lead.reviews_count,
        },
    }
    return payload, asset_urls, logo_url


def _build_brand_html(lead) -> tuple[str, str, DesignBrief | None]:
    """`ai_brand`: capture the old site, ask for a brief, render it deterministically.

    Falls back to the category template whenever the AI half yields nothing — no API key,
    a failed call, or a reply that validated down to no sections.
    """
    category = detect_category(lead.place_type)
    content = None
    if lead.website:
        try:
            content = extract_site_content(lead)
        except Exception:
            logger.exception("Site extraction failed for lead %s", lead.id)

    # Language from the business's country, so the copy is written in the local tongue.
    _country, language = detect_country_language(lead.address)

    payload, asset_urls, logo_url = _brief_payload(lead, content)
    payload["lead"]["language"] = language
    result = build_brief(payload, category=category, asset_ids=set(asset_urls))
    if result is None:
        logger.info("Design brief unavailable for lead %s; using template", lead.id)
        return (category, render_mockup_html(lead)[1], None)

    brief = DesignBrief.objects.create(
        lead=lead,
        site_content=content,
        style_key=result.style_key,
        palette_key=result.palette_key,
        font_pair_key=result.font_pair_key,
        lang=result.lang or language,
        colors=_extract_palette(content),
        sections=result.sections,
        rationale=result.rationale,
        substitutions=result.substitutions,
        model=result.model,
        raw_response=result.raw_response,
        valid=result.valid,
    )
    if not result.valid:
        logger.info("Brief %s validated to zero sections; using template", brief.id)
        return (category, render_mockup_html(lead)[1], brief)

    html = render_brief(lead, brief, asset_urls, logo_url=logo_url)
    return category, html, brief


def _extract_palette(content) -> dict:
    """Editorial palette keyed off the lead's own accent: logo first, then the screenshot.

    Always returns a palette (the editorial neutral base with a default warm accent when the
    source is monochrome or absent), so the `ai_brand` tier never falls back to the old
    catalog look.
    """
    accent = None
    if content is not None:
        logo = content.assets.filter(kind="logo").first()
        if logo and logo.file:
            try:
                with logo.file.open("rb") as fh:
                    accent = extract_accent(fh.read())
            except Exception:
                logger.warning("Logo colour read failed for content %s", content.pk)
        if accent is None and content.screenshot:
            try:
                with content.screenshot.open("rb") as fh:
                    accent = extract_accent(fh.read())
            except Exception:
                logger.warning("Screenshot colour read failed for content %s", content.pk)
    return build_palette(accent)


def _build_html(lead, tier: str) -> tuple[str, str, DesignBrief | None]:
    """Return (category, html, brief) for the requested tier, falling back to the template."""
    if tier == GenerationTier.AI_BRAND:
        return _build_brand_html(lead)

    category, template_html = render_mockup_html(lead)
    if tier == GenerationTier.AI_BUILD:
        ctx, _ = build_context(lead)
        ai_html = get_llm_client().generate_site_html(ctx)
        if ai_html:
            return category, ai_html, None
        logger.info("AI build unavailable for lead %s; using template", lead.id)
    return category, template_html, None


@shared_task
def generate_mockup(
    lead_id: int, tier: str = GenerationTier.TEMPLATE, *, seo=False, ga4_id="", chat_bot=False
) -> dict:
    lead = Lead.objects.get(pk=lead_id)
    category, html, brief = _build_html(lead, tier)

    if any([seo, ga4_id, chat_bot]):
        html = apply_enhancements(html, lead, seo=seo, ga4_id=ga4_id, chat_bot=chat_bot)

    mockup = Mockup.objects.create(
        lead=lead,
        tier=tier,
        brief=brief,
        category=category,
        html=html,
        credits=TIER_CREDITS.get(tier, 0),
    )

    rel_path = f"mockups/screenshots/{mockup.public_token}.png"
    abs_path = settings.MEDIA_ROOT / rel_path
    saved = render_html_to_png(html, str(abs_path))
    if saved:
        mockup.screenshot = rel_path
        mockup.save(update_fields=["screenshot"])

    lead.status = Lead.Status.GENERATED
    lead.save(update_fields=["status", "updated_at"])
    logger.info("Generated %s mockup for lead %s (%s)", tier, lead_id, lead.name)
    return {
        "lead_id": lead_id,
        "mockup_id": mockup.id,
        "category": category,
        "tier": tier,
        "token": str(mockup.public_token),
    }
