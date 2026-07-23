"""Concrete on-site upsell deliverables injected into a generated mockup (plan stage 7).

These make the SEO / analytics / AI-bot promises real: a LocalBusiness JSON-LD block (directly
fixes the "no structured data" scoring issue), a GA4 tag, and a lightweight chat-widget stub.
"""

import json


def localbusiness_schema(lead) -> str:
    data = {
        "@context": "https://schema.org",
        "@type": "LocalBusiness",
        "name": lead.name,
    }
    if lead.address:
        data["address"] = lead.address
    if lead.phone_number:
        data["telephone"] = lead.phone_number
    if lead.website:
        data["url"] = lead.website
    if lead.reviews_average is not None and lead.reviews_count:
        data["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": lead.reviews_average,
            "reviewCount": lead.reviews_count,
        }
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def ga4_snippet(measurement_id: str) -> str:
    return (
        f'<script async src="https://www.googletagmanager.com/gtag/js?id={measurement_id}"></script>'
        f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}"
        f"gtag('js',new Date());gtag('config','{measurement_id}');</script>"
    )


def chat_widget_snippet() -> str:
    return (
        '<div id="ai-assistant" style="position:fixed;right:20px;bottom:20px;background:#4f46e5;'
        "color:#fff;padding:12px 18px;border-radius:999px;font-family:sans-serif;font-size:14px;"
        'box-shadow:0 6px 20px rgba(0,0,0,.2);cursor:pointer;z-index:1000">Chat with us</div>'
    )


def apply_enhancements(html: str, lead, *, seo=False, ga4_id="", chat_bot=False) -> str:
    """Insert enabled upsell snippets into the HTML (head for SEO/GA4, body end for the widget)."""
    head_inject = ""
    if seo:
        head_inject += localbusiness_schema(lead)
    if ga4_id:
        head_inject += ga4_snippet(ga4_id)
    if head_inject and "</head>" in html:
        html = html.replace("</head>", head_inject + "</head>", 1)

    if chat_bot and "</body>" in html:
        html = html.replace("</body>", chat_widget_snippet() + "</body>", 1)
    return html
