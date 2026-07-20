"""Celery task wrapping the Playwright scraper (plan stage 1 / milestone M1).

Streams each scraped Place into a Lead row via the scraper's on_place callback, so leads
appear in the dashboard incrementally instead of after a full CSV dump.
"""

import logging
from concurrent.futures import ThreadPoolExecutor

from celery import shared_task
from django.db import close_old_connections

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

    def _persist(place):
        # Runs on a worker thread with no running event loop, so the Django ORM's
        # async-safety guard doesn't trip. scrape_places drives Playwright's sync API,
        # whose event loop otherwise makes on_place an "async context" for the ORM.
        # Dedup within the campaign by name+address (place_url isn't threaded through yet).
        exists = Lead.objects.filter(
            campaign=campaign, name=place.name, address=place.address
        ).exists()
        if exists:
            return 0
        Lead.from_place(place, campaign).save()
        return 1

    # Single reused thread keeps insert order deterministic and reuses one DB connection.
    with ThreadPoolExecutor(max_workers=1) as db_executor:

        def on_place(place, index, total):
            nonlocal saved
            saved += db_executor.submit(_persist, place).result()

        try:
            scrape_places(query, campaign.total, on_place=on_place)
        except Exception:
            campaign.status = Campaign.Status.FAILED
            campaign.save(update_fields=["status", "updated_at"])
            logger.exception("Scrape failed for campaign %s", campaign_id)
            raise
        finally:
            # Close the connection opened on the worker thread.
            db_executor.submit(close_old_connections).result()

    campaign.status = Campaign.Status.DONE
    campaign.save(update_fields=["status", "updated_at"])
    logger.info("Campaign %s scraped %s new leads", campaign_id, saved)
    return {"campaign_id": campaign_id, "saved": saved}
