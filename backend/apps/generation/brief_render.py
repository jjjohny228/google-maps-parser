"""Turn a validated `DesignBrief` into HTML.

Deterministic on purpose: the model decides the design, the structure and the copy, but
never writes markup. A weak brief yields a plain page; it cannot yield a broken one.

Asset ids in the brief are resolved to media URLs here — a section that references an
asset which has since been deleted simply renders in its photo-free variant. The palette
comes from `DesignBrief.colors` (extracted from the lead's own site) when present, and
falls back to the catalog palette otherwise.
"""

from __future__ import annotations

import datetime
from urllib.parse import quote

from django.template.loader import render_to_string

from apps.generation.design_catalog import get_font_pair, get_palette, get_style
from apps.generation.render import _city_from_address, _phone_href, detect_category

SECTION_TEMPLATES = {
    "hero": "sites/sections/hero.html",
    "about": "sites/sections/about.html",
    "services": "sites/sections/services.html",
    "team": "sites/sections/team.html",
    "gallery": "sites/sections/gallery.html",
    "reviews": "sites/sections/reviews.html",
    "hours_location": "sites/sections/hours_location.html",
    "contact": "sites/sections/contact.html",
    "cta": "sites/sections/cta.html",
}

# Nav anchors offered per section type, in document order.
NAV_LABELS = {
    "en": {
        "about": "About",
        "services": "Services",
        "team": "Team",
        "gallery": "Gallery",
        "reviews": "Reviews",
        "hours": "Visit",
        "contact": "Contact",
    },
    "de": {
        "about": "Über uns",
        "services": "Leistungen",
        "team": "Team",
        "gallery": "Galerie",
        "reviews": "Bewertungen",
        "hours": "Besuch",
        "contact": "Kontakt",
    },
    "ru": {
        "about": "О нас",
        "services": "Услуги",
        "team": "Команда",
        "gallery": "Галерея",
        "reviews": "Отзывы",
        "hours": "Визит",
        "contact": "Контакты",
    },
    "pl": {
        "about": "O nas",
        "services": "Usługi",
        "team": "Zespół",
        "gallery": "Galeria",
        "reviews": "Opinie",
        "hours": "Wizyta",
        "contact": "Kontakt",
    },
    "uk": {
        "about": "Про нас",
        "services": "Послуги",
        "team": "Команда",
        "gallery": "Галерея",
        "reviews": "Відгуки",
        "hours": "Візит",
        "contact": "Контакти",
    },
    "tr": {
        "about": "Hakkımızda",
        "services": "Hizmetler",
        "team": "Ekip",
        "gallery": "Galeri",
        "reviews": "Yorumlar",
        "hours": "Ziyaret",
        "contact": "İletişim",
    },
}

# Field labels are rendered, so they must follow the language the model wrote the copy in.
LABELS = {
    "en": {
        "address": "Address",
        "phone": "Phone",
        "hours": "Hours",
        "rating": "Google rating",
        "contact": "Contact",
        "directions": "Get directions",
    },
    "de": {
        "address": "Adresse",
        "phone": "Telefon",
        "hours": "Öffnungszeiten",
        "rating": "Google-Bewertung",
        "contact": "Kontakt",
        "directions": "Route planen",
    },
    "ru": {
        "address": "Адрес",
        "phone": "Телефон",
        "hours": "Часы работы",
        "rating": "Рейтинг Google",
        "contact": "Контакты",
        "directions": "Маршрут",
    },
    "pl": {
        "address": "Adres",
        "phone": "Telefon",
        "hours": "Godziny otwarcia",
        "rating": "Ocena Google",
        "contact": "Kontakt",
        "directions": "Dojazd",
    },
    "uk": {
        "address": "Адреса",
        "phone": "Телефон",
        "hours": "Години роботи",
        "rating": "Оцінка Google",
        "contact": "Контакти",
        "directions": "Маршрут",
    },
    "tr": {
        "address": "Adres",
        "phone": "Telefon",
        "hours": "Çalışma saatleri",
        "rating": "Google puanı",
        "contact": "İletişim",
        "directions": "Yol tarifi",
    },
}
REVIEWS_HEADING = {
    "en": "Rated by our customers",
    "de": "Von Kundinnen und Kunden bewertet",
    "ru": "Оценка наших клиентов",
    "pl": "Ocenione przez klientów",
    "uk": "Оцінка наших клієнтів",
    "tr": "Müşterilerimiz tarafından değerlendirildi",
}
DEFAULT_LANG = "en"

# Decorative neutral line icons for service cards — cycled, no specific meaning claimed.
SERVICE_ICONS = [
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 2l2.4 6.9H22l-6 4.4 2.3 7L12 16l-6.3 4.3 2.3-7-6-4.4h7.6z"/></svg>',
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M20 6L9 17l-5-5"/></svg>',
]


def _css_block(values: dict[str, str], indent: str = "    ") -> str:
    return "\n".join(f"{indent}--{key}: {value};" for key, value in values.items())


def _resolve_assets(section: dict, asset_urls: dict[int, str]) -> dict[str, list[str]]:
    resolved: dict[str, list[str]] = {}
    for slot, ids in (section.get("assets") or {}).items():
        urls = [asset_urls[i] for i in ids if i in asset_urls]
        if urls:
            resolved[slot] = urls
    return resolved


def _palette_for(brief, category: str) -> tuple[dict, str]:
    """Extracted colours (DesignBrief.colors) if present, else the catalog palette."""
    colors = getattr(brief, "colors", None)
    if colors and colors.get("light") and colors.get("dark"):
        on_primary = colors.get("on_primary_light", "#FFFFFF")
        return colors, on_primary
    _, palette = get_palette(brief.palette_key, category)
    return palette, "#FFFFFF"


def build_brief_context(
    lead, brief, asset_urls: dict[int, str], logo_url: str = "", lang: str = ""
) -> dict:
    lang = lang or getattr(brief, "lang", "") or DEFAULT_LANG
    if lang not in LABELS:
        lang = DEFAULT_LANG
    category = detect_category(lead.place_type)
    palette, on_primary = _palette_for(brief, category)
    _, fonts = get_font_pair(brief.font_pair_key, category)
    _, style = get_style(brief.style_key, category)

    sections = []
    for raw in brief.sections or []:
        template = SECTION_TEMPLATES.get(raw.get("type"))
        if not template:
            continue
        assets = _resolve_assets(raw, asset_urls)
        section = {**raw, "template": template, "assets": assets}
        # Team photos are attached per member so the partial needs no list indexing.
        if raw.get("type") == "team":
            photos = assets.get("team", [])
            items = raw.get("items") or []
            section["items"] = [
                {**item, "photo": photos[i] if i < len(photos) else ""}
                for i, item in enumerate(items)
            ]
        sections.append(section)

    first_cta = next((s.get("cta") for s in sections if s.get("cta")), "")
    labels = LABELS[lang]
    nav_labels = NAV_LABELS.get(lang, NAV_LABELS["en"])
    nav_anchor = {"hours_location": "hours"}
    nav_links = [
        {
            "anchor": nav_anchor.get(s["type"], s["type"]),
            "label": nav_labels.get(nav_anchor.get(s["type"], s["type"]), s["type"].title()),
        }
        for s in sections
        if s["type"] in ("about", "services", "team", "gallery", "reviews", "contact")
    ]

    maps_url = (
        f"https://www.google.com/maps/search/?api=1&query={quote(lead.name + ' ' + lead.address)}"
        if lead.address
        else ""
    )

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
        "reviews_heading": REVIEWS_HEADING.get(lang, REVIEWS_HEADING["en"]),
        "reviews_default": f"{lead.reviews_count or ''}".strip(),
        "maps_url": maps_url,
        "logo_url": logo_url,
        "nav_links": nav_links,
        "primary_cta": first_cta or labels["contact"],
        "contact_label": labels["contact"],
        "labels": labels,
        "sections": sections,
        "svg_icon_0": SERVICE_ICONS[0],
        "svg_icon_1": SERVICE_ICONS[1],
        "svg_icon_2": SERVICE_ICONS[2],
        "svg_icon_3": SERVICE_ICONS[3],
        "root_vars": _css_block(
            {
                **palette["light"],
                "on-primary": on_primary,
                "font-head": fonts["heading_stack"],
                "font-body": fonts["body_stack"],
                **style["vars"],
            }
        ),
        "dark_vars": _css_block({**palette["dark"], "on-primary": on_primary}, indent="      "),
        "fonts_css_url": fonts["css_url"],
        "year": datetime.date.today().year,
    }


def render_brief(
    lead, brief, asset_urls: dict[int, str], logo_url: str = "", lang: str = ""
) -> str:
    ctx = build_brief_context(lead, brief, asset_urls, logo_url=logo_url, lang=lang)
    return render_to_string("sites/brief_site.html", ctx)
