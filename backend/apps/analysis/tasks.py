"""Celery tasks for website analysis (plan stage 2 / milestone M2)."""

import logging

from celery import shared_task
from django.conf import settings

from apps.analysis.design_review import review_design
from apps.analysis.models import SiteAnalysis
from apps.analysis.scoring import TOTAL_CHECKS, score_website
from apps.generation.storage import upload_public
from apps.leads.models import Lead
from scraper.maps import normalize_website_url

logger = logging.getLogger(__name__)

NO_SITE_ISSUE = "Business has no website — prime candidate for a new site"

# A site is "already good" (not worth pitching a rebuild) only when BOTH stages agree:
# it passes almost all heuristics AND scores high on the AI design review.
SKIP_SITE_MIN = getattr(settings, "ANALYSIS_SKIP_SITE_MIN", TOTAL_CHECKS - 2)  # e.g. 9/11
SKIP_DESIGN_MIN = getattr(settings, "ANALYSIS_SKIP_DESIGN_MIN", 70)  # out of 100


def _is_already_good(lead) -> bool:
    """True when both stages rate the existing site highly, so we should not pitch it."""
    if lead.site_score is None or lead.site_score < SKIP_SITE_MIN:
        return False
    # No design score (no key / capture failed) => don't skip on heuristics alone.
    return lead.design_score is not None and lead.design_score >= SKIP_DESIGN_MIN


def _store_screenshot(analysis: SiteAnalysis, png: bytes) -> None:
    """Upload the full-page PNG to R2 and keep only its public URL (best-effort).

    Nothing is stored locally: the tiles were sent to the model in memory during capture, and
    the screenshot lives in R2 so both the dashboard and the generation step can reach it by
    URL. With R2 unconfigured the upload is a no-op and the URL simply stays empty.
    """
    url = upload_public(png, f"analysis/screenshots/lead-{analysis.lead_id}-{analysis.pk}.png")
    if url:
        analysis.screenshot_url = url
        analysis.save(update_fields=["screenshot_url"])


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

    # Skip leads whose site is ALREADY good — no point pitching them a rebuild. Judged on
    # both stages together: strong heuristics AND a high AI design score. If the design
    # score is unavailable (no key), we don't skip, so a good site is never dropped on the
    # heuristics alone.
    lead.status = Lead.Status.SKIPPED if _is_already_good(lead) else Lead.Status.ANALYZED

    lead.save(update_fields=update_fields)
    analysis.save()
    if design is not None and design.screenshot:
        _store_screenshot(analysis, design.screenshot)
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
