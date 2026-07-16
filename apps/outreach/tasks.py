"""Email outreach tasks (plan stages 5-6 / milestone M4).

Safe by default: OUTREACH_DRY_RUN forces the console provider so nothing is actually sent
until you configure Mailgun and flip the flag. Suppression list + dedupe guard every send.
"""
import logging

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.leads.models import Lead
from apps.outreach.emails import build_offer_email
from apps.outreach.models import Channel, OutreachAttempt, Suppression
from apps.outreach.providers import ConsoleEmailProvider, get_email_provider

logger = logging.getLogger(__name__)


def first_email(raw: str) -> str:
    for part in (raw or "").split(","):
        candidate = part.strip()
        if "@" in candidate:
            return candidate
    return ""


@shared_task
def send_offer(lead_id: int) -> dict:
    lead = Lead.objects.get(pk=lead_id)
    to_email = first_email(lead.email)

    def skip(reason):
        logger.info("send_offer skipped lead %s: %s", lead_id, reason)
        return {"lead_id": lead_id, "status": "skipped", "reason": reason}

    if not to_email:
        return skip("no email")
    if Suppression.is_suppressed(to_email):
        return skip("suppressed")
    if OutreachAttempt.objects.filter(
        lead=lead, channel=Channel.EMAIL, status=OutreachAttempt.Status.SENT
    ).exists():
        return skip("already contacted")

    mockup = lead.mockups.first()
    if mockup is None:
        return skip("no mockup generated")

    email = build_offer_email(lead, mockup, to_email)
    dry_run = getattr(settings, "OUTREACH_DRY_RUN", True)
    provider = ConsoleEmailProvider() if dry_run else get_email_provider()

    attempt = OutreachAttempt(
        lead=lead,
        channel=Channel.EMAIL,
        to_address=to_email,
        subject=email["subject"],
        body=email["text"],
        dry_run=dry_run,
    )
    result = provider.send(to_email, email["subject"], email["html"], email["text"], headers=email["headers"])
    if result.ok:
        attempt.status = OutreachAttempt.Status.SENT
        attempt.provider_message_id = result.message_id
        attempt.sent_at = timezone.now()
        attempt.save()
        lead.status = Lead.Status.CONTACTED
        lead.save(update_fields=["status", "updated_at"])
        return {"lead_id": lead_id, "status": "sent", "dry_run": dry_run, "message_id": result.message_id}

    attempt.status = OutreachAttempt.Status.FAILED
    attempt.error = result.error
    attempt.save()
    logger.warning("send_offer failed lead %s: %s", lead_id, result.error)
    return {"lead_id": lead_id, "status": "failed", "error": result.error}


@shared_task
def send_campaign_offers(campaign_id: int) -> dict:
    """Enqueue offer emails for a campaign, capped at its daily send limit (deliverability throttle)."""
    from apps.campaigns.models import Campaign

    campaign = Campaign.objects.get(pk=campaign_id)
    lead_ids = list(
        Lead.objects.filter(
            campaign=campaign,
            status=Lead.Status.GENERATED,
        )
        .exclude(email="")
        .values_list("id", flat=True)[: campaign.daily_send_limit]
    )
    for lead_id in lead_ids:
        send_offer.delay(lead_id)
    return {"campaign_id": campaign_id, "queued": len(lead_ids)}
