"""Vendored `ui-ux-pro-max` design catalog, callable from the Celery worker.

The upstream skill is a Claude Code skill that cannot run in a worker, so its data (styles,
colour palettes, font pairings, product reasoning) and its pure-stdlib BM25 search are
vendored here (`core.py`, `design_system.py`, `data/*.csv`). `recommend()` returns a compact
design-system dict — a concrete style + palette + font pair + section order — that the prompt
writer injects, so different trades and brands get genuinely different-looking mockups
instead of one baked aesthetic.

Source: ui-ux-pro-max skill v2.5.0 (only the design-system CSVs and search are vendored).
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def recommend(query: str) -> dict | None:
    """A design system (style/palette/fonts/sections) for a business query, or None on failure."""
    try:
        from apps.generation.uiux.design_system import DesignSystemGenerator

        ds = DesignSystemGenerator().generate(query)
    except Exception:
        logger.exception("ui-ux design-system lookup failed for %r", query)
        return None

    style = ds.get("style", {})
    colors = ds.get("colors", {})
    typo = ds.get("typography", {})
    pattern = ds.get("pattern", {})
    return {
        "style_name": style.get("name", ""),
        "style_keywords": style.get("keywords", ""),
        "style_effects": style.get("effects", ""),
        "palette": {
            "primary": colors.get("primary", ""),
            "secondary": colors.get("secondary", ""),
            "accent": colors.get("accent", ""),
            "background": colors.get("background", ""),
            "foreground": colors.get("foreground", ""),
            "muted": colors.get("muted", ""),
            "border": colors.get("border", ""),
        },
        "heading_font": typo.get("heading", ""),
        "body_font": typo.get("body", ""),
        "type_mood": typo.get("mood", ""),
        "section_order": pattern.get("sections", ""),
    }
