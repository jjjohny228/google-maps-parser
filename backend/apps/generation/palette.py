"""Derive a mockup palette from the lead's own site colours.

The neutral base (cream / charcoal, from the copy-site-test reference) is fixed so the page
is always legible, but the accent — the one colour a viewer reads as "their brand" — is
pulled from the source: the logo first (a brand's truest colour), then the full-page
screenshot. A near-greyscale source yields no usable accent, and the editorial default
warm tone is used instead.

Pure-ish: `extract_accent` takes image bytes and returns a hex string (or None), so it is
testable against fixtures with no ORM or network.
"""

from __future__ import annotations

import colorsys
import io
import logging

logger = logging.getLogger(__name__)

# Editorial neutral base — the constant backdrop the extracted accent sits on.
_NEUTRALS_LIGHT = {
    "bg": "#F5F0E8",
    "surface": "#FFFFFF",
    "fg": "#1C1C1A",
    "muted-fg": "#8A8278",
    "border": "rgba(28,28,26,.14)",
}
_NEUTRALS_DARK = {
    "bg": "#1C1C1A",
    "surface": "#2E2E2C",
    "fg": "#F5F0E8",
    "muted-fg": "#B8B0A4",
    "border": "rgba(245,240,232,.16)",
}
DEFAULT_ACCENT = "#C4A882"  # warm editorial gold, used when the source has no colour

# An accent is only "real" if it is colourful enough and sits in a mid-tone band: a very
# pale or very dark colour makes a poor primary (a monochrome site should fall back to the
# editorial default rather than promote a faint highlight to the brand colour).
_MIN_SATURATION = 0.25
_MIN_VALUE = 0.22
_MAX_VALUE = 0.74


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def _hls(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    r, g, b = (c / 255 for c in rgb)
    h, light, s = colorsys.rgb_to_hls(r, g, b)
    return h, light, s


def _adjust(rgb: tuple[int, int, int], light_delta: float) -> str:
    """Lighten (positive) or darken (negative) a colour in HLS space."""
    h, light, s = _hls(rgb)
    light = max(0.0, min(1.0, light + light_delta))
    r, g, b = colorsys.hls_to_rgb(h, light, s)
    return _hex((round(r * 255), round(g * 255), round(b * 255)))


def _on_color(rgb: tuple[int, int, int]) -> str:
    """Readable text colour for a filled swatch: dark charcoal or cream by luminance."""
    r, g, b = rgb
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return "#1C1C1A" if luminance > 0.6 else "#FFFFFF"


def extract_accent(image_bytes: bytes) -> str | None:
    """Return the most brand-like accent hex in an image, or None if it is near-greyscale."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img = img.convert("RGB")
            img.thumbnail((160, 160))
            # Median-cut down to a small set, then score by saturation × coverage.
            quant = img.quantize(colors=12, method=Image.Quantize.MEDIANCUT).convert("RGB")
            counts = quant.getcolors(maxcolors=4096) or []
    except Exception:
        logger.exception("Accent extraction failed")
        return None

    best: tuple[float, tuple[int, int, int]] | None = None
    total = sum(c for c, _ in counts) or 1
    for count, rgb in counts:
        _h, light, s = _hls(rgb)
        if s < _MIN_SATURATION or light < _MIN_VALUE or light > _MAX_VALUE:
            continue
        score = s * (count / total)  # a saturated colour must also actually cover the page
        if best is None or score > best[0]:
            best = (score, rgb)

    return _hex(best[1]) if best else None


def _accent_rgb(accent_hex: str) -> tuple[int, int, int]:
    h = accent_hex.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def build_palette(accent_hex: str | None) -> dict:
    """Editorial neutral base + the source accent as primary/secondary/accent, light & dark.

    Returns the same shape as a `design_catalog` palette (light/dark dicts) plus a
    `source` marker, so the renderer treats it identically.
    """
    source = "extracted"
    if not accent_hex:
        accent_hex = DEFAULT_ACCENT
        source = "default"
    rgb = _accent_rgb(accent_hex)

    light = {
        "primary": accent_hex,
        "secondary": _adjust(rgb, +0.12),
        "accent": _adjust(rgb, -0.10),
        **_NEUTRALS_LIGHT,
    }
    # On dark surfaces a mid accent needs lifting to stay readable.
    dark_accent = _adjust(rgb, +0.18)
    dark = {
        "primary": dark_accent,
        "secondary": _adjust(rgb, +0.30),
        "accent": dark_accent,
        **_NEUTRALS_DARK,
    }
    return {
        "source": source,
        "accent_hex": accent_hex,
        "on_primary_light": _on_color(rgb),
        "light": light,
        "dark": dark,
    }
