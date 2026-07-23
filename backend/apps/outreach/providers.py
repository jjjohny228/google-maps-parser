"""Email provider adapter (plan stage 6). Console by default so nothing is sent without
explicit configuration; Mailgun is the real backend, swappable via EMAIL_PROVIDER.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


@dataclass
class SendResult:
    ok: bool
    message_id: str = ""
    error: str = ""


class EmailProvider:
    def send(self, to, subject, html, text, *, headers=None, inline_images=None) -> SendResult:
        raise NotImplementedError  # pragma: no cover


class ConsoleEmailProvider(EmailProvider):
    """Logs the email instead of sending. Safe default for dev / dry runs."""

    def send(self, to, subject, html, text, *, headers=None, inline_images=None) -> SendResult:
        logger.info(
            "[console-email] to=%s subject=%s inline=%d\n%s",
            to,
            subject,
            len(inline_images or []),
            text[:500],
        )
        return SendResult(ok=True, message_id="console-dry-run")


class MailgunEmailProvider(EmailProvider):
    def __init__(self):
        self.api_key = settings.MAILGUN_API_KEY
        self.domain = settings.MAILGUN_DOMAIN
        self.base = settings.MAILGUN_API_BASE.rstrip("/")

    def send(self, to, subject, html, text, *, headers=None, inline_images=None) -> SendResult:
        if not (self.api_key and self.domain):
            return SendResult(ok=False, error="Mailgun not configured (MAILGUN_API_KEY/DOMAIN)")
        data = {
            "from": f"{settings.OUTREACH_FROM_NAME} <{settings.OUTREACH_FROM_EMAIL}>",
            "to": to,
            "subject": subject,
            "html": html,
            "text": text,
        }
        for key, value in (headers or {}).items():
            data[f"h:{key}"] = value
        # Inline images: Mailgun serves them by filename, which the html references as
        # `cid:<filename>`. The bytes are held in memory only — nothing touches disk.
        files = [
            ("inline", (img["filename"], img["content"], img.get("mimetype", "image/png")))
            for img in (inline_images or [])
        ]
        try:
            resp = requests.post(
                f"{self.base}/{self.domain}/messages",
                auth=("api", self.api_key),
                data=data,
                files=files or None,
                timeout=20,
            )
            if resp.status_code == 200:
                return SendResult(ok=True, message_id=resp.json().get("id", ""))
            return SendResult(ok=False, error=f"HTTP {resp.status_code}: {resp.text[:200]}")
        except Exception as e:
            return SendResult(ok=False, error=str(e))


def get_email_provider() -> EmailProvider:
    name = getattr(settings, "EMAIL_PROVIDER", "console").lower()
    if name == "mailgun":
        return MailgunEmailProvider()
    return ConsoleEmailProvider()
