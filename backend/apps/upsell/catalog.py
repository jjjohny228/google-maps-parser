"""Catalog of upsell offers pitched after the website (plan stage 7).

Data-only: each offer has a key, a short customer-facing pitch, and the concrete deliverable
we can actually ship onto the generated site (see enhancements.py).
"""

OFFERS = [
    {
        "key": "ai_bot",
        "title": "AI assistant on your site",
        "pitch": "A 24/7 chat assistant that answers FAQs and books appointments or tables.",
        "deliverable": "chat_widget",
    },
    {
        "key": "ai_reviews",
        "title": "AI review replies",
        "pitch": "Auto-drafted, on-brand responses to your Google reviews.",
        "deliverable": "none",
    },
    {
        "key": "seo",
        "title": "Local SEO",
        "pitch": "LocalBusiness schema, meta tags, and Google Business Profile tuning so you rank in your area.",
        "deliverable": "localbusiness_schema",
    },
    {
        "key": "analytics",
        "title": "Google Analytics (GA4)",
        "pitch": "See exactly how many people visit and where they come from.",
        "deliverable": "ga4",
    },
]

OFFERS_BY_KEY = {o["key"]: o for o in OFFERS}


def offers_for(lead) -> list[dict]:
    """Pick relevant upsells from the lead's site issues (falls back to the full catalog)."""
    issues_text = " ".join(lead.site_issues or []).lower()
    selected = []
    if "analytics" in issues_text:
        selected.append(OFFERS_BY_KEY["analytics"])
    if (
        "structured data" in issues_text
        or "seo" in issues_text
        or "meta description" in issues_text
    ):
        selected.append(OFFERS_BY_KEY["seo"])
    selected.append(OFFERS_BY_KEY["ai_bot"])
    # de-dupe, preserve order
    seen, out = set(), []
    for o in selected:
        if o["key"] not in seen:
            seen.add(o["key"])
            out.append(o)
    return out or list(OFFERS)
