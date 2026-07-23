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
from apps.outreach.messages import build_call_script, build_sms
from apps.outreach.models import Channel, OutreachAttempt, Suppression
from apps.outreach.providers import ConsoleEmailProvider, get_email_provider
from apps.outreach.telephony import (
    ConsoleSmsProvider,
    ConsoleVoiceProvider,
    get_sms_provider,
    get_voice_provider,
)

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

    dry_run = getattr(settings, "OUTREACH_DRY_RUN", True)
    # Only a real send needs the image inlined (downloaded from R2 → CID attachment); a
    # dry run just logs, so it hotlinks and downloads nothing.
    email = build_offer_email(lead, mockup, to_email, inline=not dry_run)
    provider = ConsoleEmailProvider() if dry_run else get_email_provider()

    attempt = OutreachAttempt(
        lead=lead,
        channel=Channel.EMAIL,
        to_address=to_email,
        subject=email["subject"],
        body=email["text"],
        dry_run=dry_run,
    )
    result = provider.send(
        to_email,
        email["subject"],
        email["html"],
        email["text"],
        headers=email["headers"],
        inline_images=email.get("inline_images"),
    )
    if result.ok:
        attempt.status = OutreachAttempt.Status.SENT
        attempt.provider_message_id = result.message_id
        attempt.sent_at = timezone.now()
        attempt.save()
        lead.status = Lead.Status.CONTACTED
        lead.save(update_fields=["status", "updated_at"])
        return {
            "lead_id": lead_id,
            "status": "sent",
            "dry_run": dry_run,
            "message_id": result.message_id,
        }

    attempt.status = OutreachAttempt.Status.FAILED
    attempt.error = result.error
    attempt.save()
    logger.warning("send_offer failed lead %s: %s", lead_id, result.error)
    return {"lead_id": lead_id, "status": "failed", "error": result.error}


@shared_task
def send_sms(lead_id: int) -> dict:
    """Text the lead a link to their hosted mockup (plan stage 4). Dry-run safe."""
    lead = Lead.objects.get(pk=lead_id)
    phone = (lead.phone_number or "").strip()

    def skip(reason):
        logger.info("send_sms skipped lead %s: %s", lead_id, reason)
        return {"lead_id": lead_id, "status": "skipped", "reason": reason}

    if not phone:
        return skip("no phone")
    if Suppression.is_suppressed(phone):
        return skip("suppressed")
    if OutreachAttempt.objects.filter(
        lead=lead, channel=Channel.SMS, status=OutreachAttempt.Status.SENT
    ).exists():
        return skip("already texted")
    mockup = lead.mockups.first()
    if mockup is None:
        return skip("no mockup generated")

    body = build_sms(lead, mockup)
    dry_run = getattr(settings, "OUTREACH_DRY_RUN", True)
    provider = ConsoleSmsProvider() if dry_run else get_sms_provider()

    attempt = OutreachAttempt(
        lead=lead, channel=Channel.SMS, to_address=phone, body=body, dry_run=dry_run
    )
    result = provider.send(phone, body)
    if result.ok:
        attempt.status = OutreachAttempt.Status.SENT
        attempt.provider_message_id = result.message_id
        attempt.sent_at = timezone.now()
        attempt.save()
        if lead.status == Lead.Status.GENERATED:
            lead.status = Lead.Status.CONTACTED
            lead.save(update_fields=["status", "updated_at"])
        return {"lead_id": lead_id, "status": "sent", "dry_run": dry_run}
    attempt.status = OutreachAttempt.Status.FAILED
    attempt.error = result.error
    attempt.save()
    return {"lead_id": lead_id, "status": "failed", "error": result.error}


@shared_task
def place_call(lead_id: int) -> dict:
    """Kick off an AI voice call whose goal is to capture an email / SMS consent (plan stage 4).

    The realtime conversation is handled by the LiveKit agent worker; this records the attempt
    and, in dry-run, just logs the pitch script.
    """
    lead = Lead.objects.get(pk=lead_id)
    phone = (lead.phone_number or "").strip()

    def skip(reason):
        logger.info("place_call skipped lead %s: %s", lead_id, reason)
        return {"lead_id": lead_id, "status": "skipped", "reason": reason}

    if not phone:
        return skip("no phone")
    if Suppression.is_suppressed(phone):
        return skip("suppressed")
    if OutreachAttempt.objects.filter(lead=lead, channel=Channel.VOICE).exists():
        return skip("already called")

    script = build_call_script(lead).replace("{agent_name}", settings.OUTREACH_FROM_NAME)
    dry_run = getattr(settings, "OUTREACH_DRY_RUN", True)
    provider = ConsoleVoiceProvider() if dry_run else get_voice_provider()

    attempt = OutreachAttempt(
        lead=lead, channel=Channel.VOICE, to_address=phone, body=script, dry_run=dry_run
    )
    result = provider.start_call(phone, script, context={"lead_id": lead_id})
    if result.ok:
        attempt.status = OutreachAttempt.Status.SENT
        attempt.provider_message_id = result.message_id
        attempt.sent_at = timezone.now()
        attempt.save()
        if lead.status == Lead.Status.GENERATED:
            lead.status = Lead.Status.CONTACTED
            lead.save(update_fields=["status", "updated_at"])
        return {"lead_id": lead_id, "status": "calling", "dry_run": dry_run}
    attempt.status = OutreachAttempt.Status.FAILED
    attempt.error = result.error
    attempt.save()
    return {"lead_id": lead_id, "status": "failed", "error": result.error}


@shared_task
def outreach_lead(lead_id: int) -> dict:
    """Route a lead to the best channel: email if we have one, else an AI call to capture it."""
    lead = Lead.objects.get(pk=lead_id)
    if first_email(lead.email):
        return send_offer(lead_id)
    if (lead.phone_number or "").strip():
        return place_call(lead_id)
    return {"lead_id": lead_id, "status": "skipped", "reason": "no email or phone"}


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
