"""Build the personalized offer email (plan stage 5).

Subject/body reference the lead's own site issues and link to their generated mockup.
Includes an unsubscribe link + List-Unsubscribe header for deliverability (plan stage 6).
"""

from django.conf import settings
from django.core import signing
from django.template.loader import render_to_string
from django.urls import reverse

from apps.leads.geo import detect_country_language
from apps.outreach.ai import generate_email_copy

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


def _english_copy(lead, issues: list[str]) -> dict:
    """The default English email copy — also the fallback when localisation is unavailable."""
    if lead.has_website:
        subject = f"A fresher website for {lead.name} (quick preview inside)"
        intro = (
            f"I recently came across {lead.name} and took a look at your website. A few things "
            "stood out that could be quietly costing you customers:"
        )
    else:
        subject = f"{lead.name} doesn't show up online — I built you a page"
        intro = (
            f"I went looking for {lead.name} online but couldn't find a website — which usually "
            "means people searching for you end up at a competitor instead."
        )
    return {
        "subject": subject,
        "greeting": f"Hi {lead.name} team,",
        "intro": intro,
        "homepage_intro": "So I put together a fresh homepage for you — here's how it could look:",
        "closing": (
            "If you like it, I can have it live this week and help with Google visibility and "
            "analytics. Just reply and let me know."
        ),
        "signoff": "Best,",
    }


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

    copy = _english_copy(lead, issues)
    # Rewrite the prose (and translate the issue bullets) in the business's own language when
    # a model is configured; falls back to the English copy above on any failure.
    _country, language = detect_country_language(lead.address)
    localized = generate_email_copy(
        business=lead.name, issues=issues, language=language, has_website=lead.has_website
    )
    if localized:
        copy.update(
            subject=localized.get("subject") or copy["subject"],
            greeting=localized.get("greeting") or copy["greeting"],
            intro=localized.get("intro") or copy["intro"],
            homepage_intro=localized.get("homepage_intro") or copy["homepage_intro"],
            closing=localized.get("closing") or copy["closing"],
            signoff=localized.get("signoff") or copy["signoff"],
        )
        if localized.get("issues"):
            issues = localized["issues"]

    ctx = {
        "business": lead.name,
        "issues": issues,
        "mockup_url": mockup_url,
        "screenshot_url": screenshot_url,
        "unsubscribe_url": unsub_url,
        "sender_name": settings.OUTREACH_FROM_NAME,
        "physical_address": settings.OUTREACH_PHYSICAL_ADDRESS,
        **{k: v for k, v in copy.items() if k != "subject"},
    }
    subject = copy["subject"]
    html = render_to_string("emails/offer.html", ctx)
    text = render_to_string("emails/offer.txt", ctx)
    headers = {
        "List-Unsubscribe": f"<{unsub_url}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    return {"subject": subject, "html": html, "text": text, "headers": headers}
