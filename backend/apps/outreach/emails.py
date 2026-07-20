"""Build the personalized offer email (plan stage 5).

Subject/body reference the lead's own site issues and link to their generated mockup.
Includes an unsubscribe link + List-Unsubscribe header for deliverability (plan stage 6).
"""

from django.conf import settings
from django.core import signing
from django.template.loader import render_to_string
from django.urls import reverse

UNSUB_SALT = "outreach.unsubscribe"


def make_unsubscribe_token(email: str, lead_id: int) -> str:
    return signing.dumps({"email": email.strip().lower(), "lead": lead_id}, salt=UNSUB_SALT)


def read_unsubscribe_token(token: str, max_age=None) -> dict:
    return signing.loads(token, salt=UNSUB_SALT, max_age=max_age)


def _abs(path: str) -> str:
    return f"{settings.PLATFORM_BASE_URL.rstrip('/')}{path}"


def _media_abs(rel_path: str) -> str:
    """Absolute URL for a MEDIA_ROOT-relative file (the mockup preview screenshot)."""
    media = settings.MEDIA_URL.rstrip("/")
    return _abs(f"{media}/{rel_path.lstrip('/')}")


def build_offer_email(lead, mockup, to_email: str) -> dict:
    """Return dict(subject, html, text, headers) for one lead.

    `mockup` may be None (preview before a mockup exists) — the example block and its
    screenshot are then simply omitted. The email is built from the lead's analysis issues
    either way, so it can be judged before generation.
    """
    issues = (lead.site_issues or [])[:3]
    mockup_url = _abs(mockup.get_public_url()) if mockup else ""
    screenshot_url = _media_abs(mockup.screenshot) if mockup and mockup.screenshot else ""
    unsub_url = _abs(
        reverse("outreach:unsubscribe", args=[make_unsubscribe_token(to_email, lead.id)])
    )

    if lead.has_website:
        subject = f"A fresher website for {lead.name} (quick preview inside)"
    else:
        subject = f"{lead.name} doesn't show up online — I built you a page"

    ctx = {
        "business": lead.name,
        "issues": issues,
        "has_website": lead.has_website,
        "mockup_url": mockup_url,
        "screenshot_url": screenshot_url,
        "unsubscribe_url": unsub_url,
        "sender_name": settings.OUTREACH_FROM_NAME,
        "physical_address": settings.OUTREACH_PHYSICAL_ADDRESS,
    }
    html = render_to_string("emails/offer.html", ctx)
    text = render_to_string("emails/offer.txt", ctx)
    headers = {
        "List-Unsubscribe": f"<{unsub_url}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    return {"subject": subject, "html": html, "text": text, "headers": headers}
