"""Celery task: generate a homepage mockup IMAGE for a lead (plan stage 3).

Two AI steps behind safe no-op stubs (so the pipeline runs and tests without any keys):
1. `promptgen` — an OpenAI vision model reads the lead's current-site screenshot (already in
   R2, by URL) and writes an art-direction prompt.
2. `imagegen` — kie.ai (Nano Banana 2) renders that prompt into a 9:16 mockup image.

Nothing is stored locally: the analysis screenshot already lives in R2 (its URL is handed
straight to both OpenAI and kie), and the finished mockup is uploaded to R2 too. `Mockup.image_url`
holds the public URL the preview page and outreach email read.
"""

import logging

from celery import shared_task
from django.conf import settings

from apps.generation.imagegen import get_image_client
from apps.generation.models import Mockup
from apps.generation.promptgen import build_prompt
from apps.generation.storage import upload_public
from apps.leads.geo import detect_country_language
from apps.leads.models import Lead

logger = logging.getLogger(__name__)


def _latest_screenshot_url(lead) -> str:
    """Public R2 URL of the lead's most recent analysis screenshot, or "" if none."""
    if not hasattr(lead, "analyses"):
        return ""
    analysis = lead.analyses.exclude(screenshot_url="").order_by("-created_at").first()
    return analysis.screenshot_url if analysis else ""


def _facts(lead, language: str, has_screenshot: bool) -> dict:
    return {
        "name": lead.name,
        "place_type": lead.place_type,
        "address": lead.address,
        "phone": lead.phone_number,
        "hours": lead.opens_at,
        "reviews_average": lead.reviews_average,
        "reviews_count": lead.reviews_count,
        "language": language,
        "has_screenshot": has_screenshot,
    }


@shared_task
def generate_mockup(lead_id: int, **_ignored) -> dict:
    lead = Lead.objects.get(pk=lead_id)
    screenshot_url = _latest_screenshot_url(lead)
    _country, language = detect_country_language(lead.address)

    prompt = build_prompt(_facts(lead, language, bool(screenshot_url)), screenshot_url)

    mockup = Mockup.objects.create(
        lead=lead,
        prompt=prompt or "",
        prompt_model=settings.OPENAI_MODEL,
        image_model=settings.KIE_IMAGE_MODEL,
        source_image_url=screenshot_url,
    )
    if not prompt:
        logger.info("No art-direction prompt for lead %s (no key/failed); mockup pending", lead_id)
        return _result(mockup, lead)

    result = get_image_client().render(prompt, [screenshot_url] if screenshot_url else [])

    if result.data:
        url = upload_public(result.data, f"mockups/images/{mockup.public_token}.png")
        if url:
            mockup.image_url = url
            mockup.status = Mockup.Status.READY
            lead.status = Lead.Status.GENERATED
            lead.save(update_fields=["status", "updated_at"])
        else:
            mockup.status = Mockup.Status.FAILED
            mockup.error = "image rendered but R2 upload failed (R2 not configured?)"
    else:
        mockup.status = Mockup.Status.FAILED
        mockup.error = result.error
        logger.info("Image render failed for lead %s: %s", lead_id, result.error)

    mockup.save(update_fields=["image_url", "status", "error"])
    logger.info("Generated mockup %s for lead %s (%s)", mockup.id, lead_id, mockup.status)
    return _result(mockup, lead)


def _result(mockup, lead) -> dict:
    return {
        "lead_id": lead.id,
        "mockup_id": mockup.id,
        "status": mockup.status,
        "token": str(mockup.public_token),
    }
