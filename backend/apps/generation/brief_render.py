"""Turn a validated `DesignBrief` into HTML.

Deterministic on purpose: the model decides the design, the structure and the copy, but
never writes markup. A weak brief yields a plain page; it cannot yield a broken one.

Asset ids in the brief are resolved to media URLs here — a section that references an
asset which has since been deleted simply renders in its photo-free variant.
"""

from __future__ import annotations

import datetime

from django.template.loader import render_to_string

from apps.generation.design_catalog import get_font_pair, get_palette, get_style
from apps.generation.render import _city_from_address, _phone_href, detect_category

SECTION_TEMPLATES = {
    "hero": "sites/sections/hero.html",
    "services": "sites/sections/services.html",
    "gallery": "sites/sections/gallery.html",
    "about": "sites/sections/about.html",
    "testimonials": "sites/sections/testimonials.html",
    "hours_location": "sites/sections/hours_location.html",
    "cta": "sites/sections/cta.html",
    "contact": "sites/sections/contact.html",
}

# Field labels are rendered, so they must follow the language the model wrote the copy in.
# The brief carries that language: the model chose it, so it is the one thing that knows.
LABELS = {
    "en": {
        "address": "Address",
        "phone": "Phone",
        "hours": "Hours",
        "rating": "Google rating",
        "contact": "Contact",
    },
    "de": {
        "address": "Adresse",
        "phone": "Telefon",
        "hours": "Öffnungszeiten",
        "rating": "Google-Bewertung",
        "contact": "Kontakt",
    },
    "ru": {
        "address": "Адрес",
        "phone": "Телефон",
        "hours": "Часы работы",
        "rating": "Рейтинг Google",
        "contact": "Контакты",
    },
    "pl": {
        "address": "Adres",
        "phone": "Telefon",
        "hours": "Godziny otwarcia",
        "rating": "Ocena Google",
        "contact": "Kontakt",
    },
}
DEFAULT_LANG = "en"


def _css_block(values: dict[str, str], indent: str = "    ") -> str:
    return "\n".join(f"{indent}--{key}: {value};" for key, value in values.items())


def _resolve_assets(section: dict, asset_urls: dict[int, str]) -> dict[str, list[str]]:
    resolved: dict[str, list[str]] = {}
    for slot, ids in (section.get("assets") or {}).items():
        urls = [asset_urls[i] for i in ids if i in asset_urls]
        if urls:
            resolved[slot] = urls
    return resolved


def build_brief_context(
    lead, brief, asset_urls: dict[int, str], logo_url: str = "", lang: str = ""
) -> dict:
    lang = lang or getattr(brief, "lang", "") or DEFAULT_LANG
    if lang not in LABELS:
        lang = DEFAULT_LANG
    category = detect_category(lead.place_type)
    _, palette = get_palette(brief.palette_key, category)
    _, fonts = get_font_pair(brief.font_pair_key, category)
    _, style = get_style(brief.style_key, category)

    sections = []
    for raw in brief.sections or []:
        template = SECTION_TEMPLATES.get(raw.get("type"))
        if not template:
            continue
        sections.append({**raw, "template": template, "assets": _resolve_assets(raw, asset_urls)})

    first_cta = next((s.get("cta") for s in sections if s.get("cta")), "")
    labels = LABELS[lang]

    return {
        "lang": lang,
        "name": lead.name,
        "category_label": lead.place_type or "",
        "meta_description": next((s.get("body", "") for s in sections if s.get("body")), lead.name),
        "phone": lead.phone_number,
        "phone_href": _phone_href(lead.phone_number),
        "address": lead.address,
        "city": _city_from_address(lead.address),
        "hours": lead.opens_at,
        "rating": lead.reviews_average,
        "reviews_count": lead.reviews_count,
        "logo_url": logo_url,
        "primary_cta": first_cta or labels["contact"],
        "contact_label": labels["contact"],
        "labels": labels,
        "sections": sections,
        "root_vars": _css_block(
            {
                **palette["light"],
                "font-head": fonts["heading_stack"],
                "font-body": fonts["body_stack"],
                **style["vars"],
            }
        ),
        "dark_vars": _css_block(palette["dark"], indent="      "),
        "fonts_css_url": fonts["css_url"],
        "year": datetime.date.today().year,
    }


def render_brief(
    lead, brief, asset_urls: dict[int, str], logo_url: str = "", lang: str = ""
) -> str:
    ctx = build_brief_context(lead, brief, asset_urls, logo_url=logo_url, lang=lang)
    return render_to_string("sites/brief_site.html", ctx)
