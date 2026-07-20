"""Celery tasks for website analysis (plan stage 2 / milestone M2)."""

import logging

from celery import shared_task
from django.core.files.base import ContentFile

from apps.analysis.design_review import review_design
from apps.analysis.models import SiteAnalysis
from apps.analysis.scoring import score_website
from apps.leads.models import Lead
from scraper.maps import normalize_website_url

logger = logging.getLogger(__name__)

NO_SITE_ISSUE = "Business has no website — prime candidate for a new site"


def _attach_images(analysis: SiteAnalysis, png: bytes, tiles: list[bytes]) -> None:
    """Store the full-page PNG and the tiles that were sent to the model (best-effort)."""
    try:
        analysis.screenshot.save(
            f"lead-{analysis.lead_id}-{analysis.pk}.png", ContentFile(png), save=True
        )
    except Exception:
        logger.exception("Could not store design screenshot for analysis %s", analysis.pk)
        return
    paths = []
    for index, tile in enumerate(tiles):
        try:
            name = f"analysis/tiles/lead-{analysis.lead_id}-{analysis.pk}-{index:02d}.png"
            paths.append(analysis.screenshot.storage.save(name, ContentFile(tile)))
        except Exception:
            logger.exception("Could not store tile %s for analysis %s", index, analysis.pk)
    if paths:
        analysis.tiles = paths
        analysis.save(update_fields=["tiles"])


@shared_task
def analyze_lead(lead_id: int) -> dict:
    lead = Lead.objects.get(pk=lead_id)

    normalized = normalize_website_url(lead.website) if lead.website else ""
    if not normalized:
        lead.has_website = False
        lead.site_score = None
        lead.site_issues = [NO_SITE_ISSUE]
        lead.status = Lead.Status.ANALYZED
        lead.save(
            update_fields=["has_website", "site_score", "site_issues", "status", "updated_at"]
        )
        SiteAnalysis.objects.create(lead=lead, reachable=False, site_issues=[NO_SITE_ISSUE])
        return {"lead_id": lead_id, "score": None, "has_website": False}

    report = score_website(normalized)
    lead.has_website = True
    lead.site_score = report.score
    lead.site_issues = report.issues
    lead.status = Lead.Status.ANALYZED

    update_fields = ["has_website", "site_score", "site_issues", "status", "updated_at"]

    analysis = SiteAnalysis(
        lead=lead,
        url=normalized,
        reachable=report.reachable,
        site_score=report.score,
        site_issues=report.issues,
        site_checks=report.checks,
        fetch_seconds=report.elapsed or None,
    )

    # Independent AI visual design score, judged on the homepage. Best-effort: `design` is
    # None when the screenshot failed, and `design.score` is None when the vision client
    # had nothing to say (no API key) — the screenshot is still worth keeping in that case.
    design = review_design(normalized, context={"name": lead.name, "category": lead.place_type})
    if design is not None:
        analysis.design_url = design.url
        analysis.design_score = design.score
        analysis.design_notes = design.notes
        analysis.design_summary = design.summary
        analysis.design_model = design.model
        analysis.design_raw_response = design.raw_response
    if design is not None and design.score is not None:
        lead.design_score = design.score
        lead.design_notes = design.notes
        lead.design_summary = design.summary
        update_fields += ["design_score", "design_notes", "design_summary"]
        logger.info("Design review lead %s: design_score=%s", lead_id, design.score)
    else:
        logger.info("Design review lead %s: unavailable (no key / capture or AI failed)", lead_id)

    lead.save(update_fields=update_fields)
    analysis.save()
    if design is not None and design.screenshot:
        _attach_images(analysis, design.screenshot, design.tiles)
    logger.info(
        "Analyzed lead %s (%s): score=%s issues=%s",
        lead_id,
        lead.name,
        report.score,
        len(report.issues),
    )
    return {"lead_id": lead_id, "score": report.score, "issues": report.issues}


@shared_task
def analyze_campaign(campaign_id: int) -> dict:
    lead_ids = list(
        Lead.objects.filter(campaign_id=campaign_id, status=Lead.Status.SCRAPED).values_list(
            "id", flat=True
        )
    )
    for lead_id in lead_ids:
        analyze_lead.delay(lead_id)
    return {"campaign_id": campaign_id, "queued": len(lead_ids)}
