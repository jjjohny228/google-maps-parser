"""Infer a business's country and language from its scraped address.

Google Maps addresses end with the country name (localized to the search locale, usually
English here), e.g. "Goltzstraße 52, 10781 Berlin, Germany". That last chunk is mapped to
an ISO country and a primary language, used to write the mockup copy and the outreach
email in the recipient's own language.

Pure functions, no ORM — testable directly.
"""

from __future__ import annotations

# Country name (as Maps writes it) → (ISO-2 country, primary language code).
# Kept to the markets this pipeline actually targets; extend as needed.
_COUNTRY_TABLE: dict[str, tuple[str, str]] = {
    "germany": ("DE", "de"),
    "deutschland": ("DE", "de"),
    "austria": ("AT", "de"),
    "österreich": ("AT", "de"),
    "switzerland": ("CH", "de"),
    "schweiz": ("CH", "de"),
    "poland": ("PL", "pl"),
    "polska": ("PL", "pl"),
    "ukraine": ("UA", "uk"),
    "україна": ("UA", "uk"),
    "turkey": ("TR", "tr"),
    "türkiye": ("TR", "tr"),
    "france": ("FR", "fr"),
    "netherlands": ("NL", "nl"),
    "nederland": ("NL", "nl"),
    "spain": ("ES", "es"),
    "españa": ("ES", "es"),
    "italy": ("IT", "it"),
    "italia": ("IT", "it"),
    "united kingdom": ("GB", "en"),
    "united states": ("US", "en"),
    "usa": ("US", "en"),
    "ireland": ("IE", "en"),
}

DEFAULT_COUNTRY = ""
DEFAULT_LANGUAGE = "en"


def detect_country_language(address: str) -> tuple[str, str]:
    """Return (ISO-2 country, language code) from an address's trailing country name.

    Falls back to ("", "en") when the country is absent or unrecognised.
    """
    parts = [p.strip().lower() for p in (address or "").split(",") if p.strip()]
    if not parts:
        return DEFAULT_COUNTRY, DEFAULT_LANGUAGE
    last = parts[-1]
    if last in _COUNTRY_TABLE:
        return _COUNTRY_TABLE[last]
    # Some addresses append a region after the country; scan the last few chunks.
    for chunk in reversed(parts[-3:]):
        if chunk in _COUNTRY_TABLE:
            return _COUNTRY_TABLE[chunk]
    return DEFAULT_COUNTRY, DEFAULT_LANGUAGE
