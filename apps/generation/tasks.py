"""Celery task: generate a mockup for a lead (plan stage 3 / milestones M3 + M6).

Tier 1 (template) is the default and always works offline. AI tiers use the ai.py clients and
transparently fall back to the template / Playwright screenshot when no provider is configured.
Optional upsell enhancements (SEO schema, GA4, chat widget) can be injected on the way out.
"""

import logging

from celery import shared_task
from django.conf import settings

from apps.campaigns.models import GenerationTier
from apps.generation.ai import get_image_client, get_llm_client
from apps.generation.models import TIER_CREDITS, Mockup
from apps.generation.render import build_context, render_mockup_html
from apps.generation.screenshot import render_html_to_png
from apps.leads.models import Lead
from apps.upsell.enhancements import apply_enhancements

logger = logging.getLogger(__name__)


def _build_html(lead, tier: str) -> tuple[str, str]:
    """Return (category, html) for the requested tier, falling back to the template."""
    category, template_html = render_mockup_html(lead)
    if tier == GenerationTier.AI_BUILD:
        ctx, _ = build_context(lead)
        ai_html = get_llm_client().generate_site_html(ctx)
        if ai_html:
            return category, ai_html
        logger.info("AI build unavailable for lead %s; using template", lead.id)
    return category, template_html


@shared_task
def generate_mockup(
    lead_id: int, tier: str = GenerationTier.TEMPLATE, *, seo=False, ga4_id="", chat_bot=False
) -> dict:
    lead = Lead.objects.get(pk=lead_id)
    category, html = _build_html(lead, tier)

    if any([seo, ga4_id, chat_bot]):
        html = apply_enhancements(html, lead, seo=seo, ga4_id=ga4_id, chat_bot=chat_bot)

    mockup = Mockup.objects.create(
        lead=lead,
        tier=tier,
        category=category,
        html=html,
        credits=TIER_CREDITS.get(tier, 0),
    )

    rel_path = f"mockups/screenshots/{mockup.public_token}.png"
    abs_path = settings.MEDIA_ROOT / rel_path
    saved = False
    if tier == GenerationTier.AI_IMAGE:
        ctx, _ = build_context(lead)
        image_bytes = get_image_client().generate_mockup_image(ctx)
        if image_bytes:
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            abs_path.write_bytes(image_bytes)
            saved = True
    if not saved:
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
