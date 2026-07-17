"""Celery task wrapping the Playwright scraper (plan stage 1 / milestone M1).

Streams each scraped Place into a Lead row via the scraper's on_place callback, so leads
appear in the dashboard incrementally instead of after a full CSV dump.
"""

import logging

from celery import shared_task

from apps.campaigns.models import Campaign
from apps.leads.models import Lead
from scraper import scrape_places

logger = logging.getLogger(__name__)


@shared_task(bind=True)
def run_campaign_scrape(self, campaign_id: int) -> dict:
    campaign = Campaign.objects.get(pk=campaign_id)
    campaign.status = Campaign.Status.SCRAPING
    campaign.save(update_fields=["status", "updated_at"])

    query = f"{campaign.query} {campaign.location}".strip()
    saved = 0

    def on_place(place, index, total):
        nonlocal saved
        # Dedup within the campaign by name+address (place_url isn't threaded through yet).
        exists = Lead.objects.filter(
            campaign=campaign, name=place.name, address=place.address
        ).exists()
        if exists:
            return
        Lead.from_place(place, campaign).save()
        saved += 1

    try:
        scrape_places(query, campaign.total, on_place=on_place)
    except Exception:
        campaign.status = Campaign.Status.FAILED
        campaign.save(update_fields=["status", "updated_at"])
        logger.exception("Scrape failed for campaign %s", campaign_id)
        raise

    campaign.status = Campaign.Status.DONE
    campaign.save(update_fields=["status", "updated_at"])
    logger.info("Campaign %s scraped %s new leads", campaign_id, saved)
    return {"campaign_id": campaign_id, "saved": saved}
