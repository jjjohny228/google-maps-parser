"""Celery tasks for website analysis (plan stage 2 / milestone M2)."""

import logging

from celery import shared_task

from apps.analysis.scoring import score_website
from apps.leads.models import Lead
from scraper.maps import normalize_website_url

logger = logging.getLogger(__name__)

NO_SITE_ISSUE = "Business has no website — prime candidate for a new site"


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
        return {"lead_id": lead_id, "score": None, "has_website": False}

    report = score_website(normalized)
    lead.has_website = True
    lead.site_score = report.score
    lead.site_issues = report.issues
    lead.status = Lead.Status.ANALYZED
    lead.save(update_fields=["has_website", "site_score", "site_issues", "status", "updated_at"])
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
