"""SMS + voice provider adapters (plan stage 4 / milestone M5).

Console providers are the safe default — they log instead of contacting anyone. Real backends
(Twilio SMS, LiveKit voice agent over a SIP trunk) activate only when configured AND
OUTREACH_DRY_RUN is off. See providers.py for the shared SendResult.
"""

from __future__ import annotations

import logging

import requests
from django.conf import settings

from apps.outreach.providers import SendResult

logger = logging.getLogger(__name__)


# --- SMS ---
class SmsProvider:
    def send(self, to: str, body: str) -> SendResult:  # pragma: no cover
        raise NotImplementedError


class ConsoleSmsProvider(SmsProvider):
    def send(self, to: str, body: str) -> SendResult:
        logger.info("[console-sms] to=%s\n%s", to, body)
        return SendResult(ok=True, message_id="console-dry-run")


class TwilioSmsProvider(SmsProvider):
    def send(self, to: str, body: str) -> SendResult:
        sid, token, from_ = (
            settings.TWILIO_ACCOUNT_SID,
            settings.TWILIO_AUTH_TOKEN,
            settings.TWILIO_FROM_NUMBER,
        )
        if not (sid and token and from_):
            return SendResult(ok=False, error="Twilio not configured (SID/TOKEN/FROM)")
        try:
            resp = requests.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                auth=(sid, token),
                data={"From": from_, "To": to, "Body": body},
                timeout=20,
            )
            if resp.status_code in (200, 201):
                return SendResult(ok=True, message_id=resp.json().get("sid", ""))
            return SendResult(ok=False, error=f"HTTP {resp.status_code}: {resp.text[:200]}")
        except Exception as e:
            return SendResult(ok=False, error=str(e))


# --- Voice ---
class VoiceProvider:
    def start_call(self, to: str, script: str, *, context=None) -> SendResult:  # pragma: no cover
        raise NotImplementedError


class ConsoleVoiceProvider(VoiceProvider):
    def start_call(self, to: str, script: str, *, context=None) -> SendResult:
        logger.info("[console-voice] call to=%s with script:\n%s", to, script)
        return SendResult(ok=True, message_id="console-dry-run")


class LiveKitVoiceProvider(VoiceProvider):
    """Dispatches an outbound call to the LiveKit AI voice agent over a SIP trunk.

    The realtime agent itself runs as a separate LiveKit Agents worker process (STT->LLM->TTS);
    this only kicks off the outbound SIP call and hands it the pitch script/context. Wiring the
    LiveKit SIP dispatch API is deferred until an account + SIP trunk exist.
    """

    def start_call(self, to: str, script: str, *, context=None) -> SendResult:
        if not (settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET):
            return SendResult(ok=False, error="LiveKit not configured (URL/API_KEY/API_SECRET)")
        return SendResult(
            ok=False, error="LiveKit SIP dispatch not implemented yet (needs SIP trunk)"
        )


def get_sms_provider() -> SmsProvider:
    if getattr(settings, "SMS_PROVIDER", "console").lower() == "twilio":
        return TwilioSmsProvider()
    return ConsoleSmsProvider()


def get_voice_provider() -> VoiceProvider:
    if getattr(settings, "VOICE_PROVIDER", "console").lower() == "livekit":
        return LiveKitVoiceProvider()
    return ConsoleVoiceProvider()
