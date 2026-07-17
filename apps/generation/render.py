"""Category detection + template context (plan stage 3, tier 1: category template + swap).

One template per category; we swap in the lead's name/contact data. Detection is keyword-based
off the scraped place_type, falling back to a universal template.
"""

import datetime
import re

from django.template.loader import render_to_string

# category key -> (template, keywords that map a place_type to it, copy dict)
CATEGORIES = {
    "restaurant": {
        "template": "sites/restaurant.html",
        "keywords": (
            "restaurant",
            "cafe",
            "café",
            "coffee",
            "bar",
            "bistro",
            "pizzeria",
            "diner",
            "eatery",
            "grill",
            "steakhouse",
            "bakery",
            "food",
        ),
        "category_label": "Restaurant",
        "kicker": "Now serving",
        "headline": "A better table at {name}",
        "tagline": "Fresh plates, warm service, and a room worth staying in. Reserve your table in seconds.",
        "services_title": "What we serve",
        "services_intro": "A short menu done well — seasonal, local, made to order.",
        "services": [
            {
                "title": "Seasonal kitchen",
                "desc": "A rotating menu built around what's fresh this week.",
            },
            {
                "title": "Reserve a table",
                "desc": "Book online in seconds — no phone tag, instant confirmation.",
            },
            {
                "title": "Private events",
                "desc": "Birthdays, teams, and celebrations hosted in our space.",
            },
        ],
        "cta_label": "Book a table",
        "visit_intro": "Walk in or reserve ahead — we'll have your table ready.",
        "cta_headline": "Hungry yet?",
        "cta_sub": "Reserve your table now and skip the wait.",
    },
    "dental": {
        "template": "sites/dental.html",
        "keywords": (
            "dentist",
            "dental",
            "orthodont",
            "clinic",
            "medical",
            "doctor",
            "physio",
            "chiropract",
            "health",
            "care",
            "practice",
        ),
        "category_label": "Dental Clinic",
        "kicker": "Accepting new patients",
        "headline": "Modern dental care at {name}",
        "tagline": "Gentle, on-time appointments with a team that explains everything. Book online today.",
        "services_title": "Our services",
        "services_intro": "Comprehensive care for the whole family, in one calm place.",
        "services": [
            {
                "title": "Checkups & cleaning",
                "desc": "Routine exams and hygiene to keep smiles healthy.",
            },
            {
                "title": "Cosmetic dentistry",
                "desc": "Whitening, veneers, and confident everyday smiles.",
            },
            {"title": "Same-day booking", "desc": "Online scheduling with real-time availability."},
        ],
        "cta_label": "Book appointment",
        "visit_intro": "New patients welcome. Book online or give us a call.",
        "cta_headline": "Ready for a healthier smile?",
        "cta_sub": "Book your appointment online in under a minute.",
    },
    "universal": {
        "template": "sites/universal.html",
        "keywords": (),
        "category_label": "Local Business",
        "kicker": "Welcome",
        "headline": "Welcome to {name}",
        "tagline": "Trusted by the neighborhood. See what we offer and get in touch today.",
        "services_title": "What we do",
        "services_intro": "Quality work, fair prices, and service you can count on.",
        "services": [
            {
                "title": "Quality service",
                "desc": "Experienced, reliable, and focused on doing it right.",
            },
            {"title": "Easy to reach", "desc": "Call or message us — we respond fast."},
            {
                "title": "Local & trusted",
                "desc": "Proudly serving customers in the area for years.",
            },
        ],
        "cta_label": "Get in touch",
        "visit_intro": "Stop by or reach out — we're happy to help.",
        "cta_headline": "Let's work together",
        "cta_sub": "Reach out today and we'll take it from there.",
    },
}


def detect_category(place_type: str) -> str:
    text = (place_type or "").lower()
    for key, cfg in CATEGORIES.items():
        if any(kw in text for kw in cfg["keywords"]):
            return key
    return "universal"


def _phone_href(phone: str) -> str:
    return re.sub(r"[^\d+]", "", phone or "")


def _city_from_address(address: str) -> str:
    # Last comma-separated chunk is usually the city/country; keep it short.
    parts = [p.strip() for p in (address or "").split(",") if p.strip()]
    return parts[-1] if parts else ""


def build_context(lead) -> dict:
    cat = detect_category(lead.place_type)
    cfg = CATEGORIES[cat]
    name = lead.name or cfg["category_label"]
    ctx = {
        "name": name,
        "category_label": cfg["category_label"],
        "kicker": cfg["kicker"],
        "headline": cfg["headline"].format(name=name),
        "tagline": cfg["tagline"],
        "services_title": cfg["services_title"],
        "services_intro": cfg["services_intro"],
        "services": cfg["services"],
        "cta_label": cfg["cta_label"],
        "visit_intro": cfg["visit_intro"],
        "cta_headline": cfg["cta_headline"],
        "cta_sub": cfg["cta_sub"],
        "phone": lead.phone_number,
        "phone_href": _phone_href(lead.phone_number),
        "address": lead.address,
        "city": _city_from_address(lead.address),
        "hours": lead.opens_at,
        "email": "",  # never expose scraped emails on the public mockup
        "year": datetime.date.today().year,
    }
    return ctx, cat


def render_mockup_html(lead) -> tuple[str, str]:
    """Return (category_key, rendered_html) for a lead."""
    ctx, cat = build_context(lead)
    html = render_to_string(CATEGORIES[cat]["template"], ctx)
    return cat, html
