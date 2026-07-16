"""Celery task: generate a tier-1 (template) mockup for a lead (plan stage 3 / milestone M3)."""
import logging

from celery import shared_task
from django.conf import settings

from apps.campaigns.models import GenerationTier
from apps.generation.models import TIER_CREDITS, Mockup
from apps.generation.render import render_mockup_html
from apps.generation.screenshot import render_html_to_png
from apps.leads.models import Lead

logger = logging.getLogger(__name__)


@shared_task
def generate_mockup(lead_id: int, tier: str = GenerationTier.TEMPLATE) -> dict:
    lead = Lead.objects.get(pk=lead_id)

    if tier == GenerationTier.TEMPLATE:
        category, html = render_mockup_html(lead)
    else:
        # AI tiers land in M6; for now fall back to the template renderer.
        logger.warning("Tier %s not implemented yet; using template for lead %s", tier, lead_id)
        category, html = render_mockup_html(lead)

    mockup = Mockup.objects.create(
        lead=lead,
        tier=tier,
        category=category,
        html=html,
        credits=TIER_CREDITS.get(tier, 0),
    )

    rel_path = f"mockups/screenshots/{mockup.public_token}.png"
    abs_path = settings.MEDIA_ROOT / rel_path
    if render_html_to_png(html, str(abs_path)):
        mockup.screenshot = rel_path
        mockup.save(update_fields=["screenshot"])

    lead.status = Lead.Status.GENERATED
    lead.save(update_fields=["status", "updated_at"])
    logger.info("Generated %s mockup for lead %s (%s)", tier, lead_id, lead.name)
    return {"lead_id": lead_id, "mockup_id": mockup.id, "category": category, "token": str(mockup.public_token)}
