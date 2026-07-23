"""Build the personalized offer email (plan stage 5).

Subject/body reference the lead's own site issues and link to their generated mockup.
Adds a List-Unsubscribe header for deliverability (no visible unsubscribe line / physical
address in the body, by request) (plan stage 6).
"""

from django.conf import settings
from django.core import signing
from django.template.loader import render_to_string
from django.urls import reverse

from apps.generation.storage import download
from apps.leads.geo import detect_country_language
from apps.outreach.ai import generate_email_copy

UNSUB_SALT = "outreach.unsubscribe"
INLINE_CID = "mockup.png"  # Content-ID the email <img> references for the inlined mockup


def make_unsubscribe_token(email: str, lead_id: int) -> str:
    return signing.dumps({"email": email.strip().lower(), "lead": lead_id}, salt=UNSUB_SALT)


def read_unsubscribe_token(token: str, max_age=None) -> dict:
    return signing.loads(token, salt=UNSUB_SALT, max_age=max_age)


def _abs(path: str) -> str:
    return f"{settings.PLATFORM_BASE_URL.rstrip('/')}{path}"


def _english_copy(lead) -> dict:
    """The default English email copy — also the fallback when localisation is unavailable.

    Positive framing: we improved the design of their site, here's how it looks — no
    problem-listing.
    """
    if lead.has_website:
        subject = f"An improved design for {lead.name} (quick preview inside)"
        intro = (
            f"I came across {lead.name} and put together an improved design for your website — "
            "here's how it could look:"
        )
    else:
        subject = f"A website design for {lead.name} (quick preview inside)"
        intro = (
            f"I came across {lead.name} and put together a website design for you — here's how "
            "it could look:"
        )
    return {
        "subject": subject,
        "greeting": f"Hi {lead.name} team,",
        "intro": intro,
        "homepage_intro": "Here's the homepage design:",
        "closing": (
            "If you like it, I can have it live this week and help with Google visibility and "
            "analytics. Just reply and let me know."
        ),
        "signoff": "Best,",
    }


def build_offer_email(lead, mockup, to_email: str, *, inline: bool = False) -> dict:
    """Return dict(subject, html, text, headers, inline_images) for one lead.

    `mockup` may be None (preview before a mockup exists) — the example block and its
    screenshot are then simply omitted. The email leads with the improved design, not a
    list of the site's problems.

    `inline=True` (real send) downloads the mockup from R2 and embeds it as a CID attachment
    so mail clients don't block it; `inline=False` (dashboard preview) hotlinks the R2 URL so
    it renders in the browser. Nothing is written to disk either way.
    """
    mockup_url = _abs(mockup.get_public_url()) if mockup else ""
    screenshot_url = ""
    inline_images: list[dict] = []
    if mockup and mockup.image_url:
        if inline:
            data = download(mockup.image_url)
            if data:
                screenshot_url = f"cid:{INLINE_CID}"
                inline_images.append(
                    {"filename": INLINE_CID, "content": data, "mimetype": "image/png"}
                )
            else:
                screenshot_url = mockup.image_url  # download failed → hotlink fallback
        else:
            screenshot_url = mockup.image_url  # preview → hotlink
    unsub_url = _abs(
        reverse("outreach:unsubscribe", args=[make_unsubscribe_token(to_email, lead.id)])
    )

    copy = _english_copy(lead)
    # Rewrite the prose in the business's own language when a model is configured; falls back
    # to the English copy above on any failure.
    _country, language = detect_country_language(lead.address)
    localized = generate_email_copy(
        business=lead.name, language=language, has_website=lead.has_website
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

    ctx = {
        "business": lead.name,
        "mockup_url": mockup_url,
        "screenshot_url": screenshot_url,
        "unsubscribe_url": unsub_url,  # still used by the List-Unsubscribe header below
        "sender_name": settings.OUTREACH_FROM_NAME,
        **{k: v for k, v in copy.items() if k != "subject"},
    }
    subject = copy["subject"]
    html = render_to_string("emails/offer.html", ctx)
    text = render_to_string("emails/offer.txt", ctx)
    headers = {
        "List-Unsubscribe": f"<{unsub_url}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    return {
        "subject": subject,
        "html": html,
        "text": text,
        "headers": headers,
        "inline_images": inline_images,
    }
