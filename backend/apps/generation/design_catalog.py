"""Curated design catalog for the `ai_brand` tier.

Static repo data, not a DB table: the LLM picks one style + one palette + one font pair
from these lists, and the renderer turns the chosen ids into CSS variables. Values were
pulled from the `ui-ux-pro-max` skill's WCAG-checked palette and pairing sets — that skill
is a Claude Code skill and cannot be invoked from a Celery worker, so its output is baked
in here at design time.

Deliberately small (12 palettes, 8 pairings, 5 styles). The whole catalog has to fit in
the prompt and be reviewable by eye; a choice among 161 palettes is not a better choice.

Palette variable names match the ones `templates/sites/base_site.html` already declares.
"""

from __future__ import annotations

# --- Palettes -------------------------------------------------------------------------
# Each entry carries a full light set and a full dark set. `mood` is what the model reads
# when choosing, so it describes the feeling, not the hex values.

PALETTES: dict[str, dict] = {
    "bakery-warm": {
        "name": "Bakery Warm",
        "mood": "warm brown and cream, homely, artisanal, unhurried",
        "light": {
            "primary": "#92400E",
            "secondary": "#B45309",
            "accent": "#B45309",
            "bg": "#FEF3C7",
            "surface": "#FFFFFF",
            "fg": "#78350F",
            "muted-fg": "#7C5A3A",
            "border": "#FDE68A",
        },
        "dark": {
            "primary": "#FBBF24",
            "secondary": "#F59E0B",
            "accent": "#FCD34D",
            "bg": "#1C1206",
            "surface": "#2A1C0C",
            "fg": "#FEF3C7",
            "muted-fg": "#D6BE96",
            "border": "#4A331A",
        },
    },
    "appetite-red": {
        "name": "Appetite Red",
        "mood": "appetising red with warm gold, lively, urban restaurant",
        "light": {
            "primary": "#DC2626",
            "secondary": "#F87171",
            "accent": "#A16207",
            "bg": "#FEF2F2",
            "surface": "#FFFFFF",
            "fg": "#450A0A",
            "muted-fg": "#7F4B4B",
            "border": "#FECACA",
        },
        "dark": {
            "primary": "#F87171",
            "secondary": "#FCA5A5",
            "accent": "#FBBF24",
            "bg": "#180708",
            "surface": "#26100F",
            "fg": "#FEF2F2",
            "muted-fg": "#D8ADAD",
            "border": "#4C1D1D",
        },
    },
    "market-orange": {
        "name": "Market Orange",
        "mood": "bright orange with a blue accent, neighbourhood, energetic, casual",
        "light": {
            "primary": "#EA580C",
            "secondary": "#F97316",
            "accent": "#2563EB",
            "bg": "#FFF7ED",
            "surface": "#FFFFFF",
            "fg": "#0F172A",
            "muted-fg": "#64748B",
            "border": "#FCEAE1",
        },
        "dark": {
            "primary": "#FB923C",
            "secondary": "#FDBA74",
            "accent": "#60A5FA",
            "bg": "#0F1117",
            "surface": "#1B1E27",
            "fg": "#F8FAFC",
            "muted-fg": "#94A3B8",
            "border": "#333A48",
        },
    },
    "clinical-teal": {
        "name": "Clinical Teal",
        "mood": "medical teal with health green, calm, competent, reassuring",
        "light": {
            "primary": "#0891B2",
            "secondary": "#22D3EE",
            "accent": "#16A34A",
            "bg": "#F0FDFA",
            "surface": "#FFFFFF",
            "fg": "#134E4A",
            "muted-fg": "#4C7A76",
            "border": "#CCFBF1",
        },
        "dark": {
            "primary": "#22D3EE",
            "secondary": "#67E8F9",
            "accent": "#4ADE80",
            "bg": "#04191A",
            "surface": "#0B2A2B",
            "fg": "#F0FDFA",
            "muted-fg": "#9DC4C1",
            "border": "#1C4644",
        },
    },
    "dental-sky": {
        "name": "Dental Sky",
        "mood": "clean sky blue, hygienic, modern practice, friendly",
        "light": {
            "primary": "#0284C7",
            "secondary": "#38BDF8",
            "accent": "#0EA5E9",
            "bg": "#F0F9FF",
            "surface": "#FFFFFF",
            "fg": "#0C4A6E",
            "muted-fg": "#4E7A94",
            "border": "#BAE6FD",
        },
        "dark": {
            "primary": "#38BDF8",
            "secondary": "#7DD3FC",
            "accent": "#0EA5E9",
            "bg": "#04141F",
            "surface": "#0B2333",
            "fg": "#F0F9FF",
            "muted-fg": "#9CBDD1",
            "border": "#1B3F55",
        },
    },
    "spa-blush": {
        "name": "Spa Blush",
        "mood": "soft pink with lavender, gentle, indulgent, feminine",
        "light": {
            "primary": "#EC4899",
            "secondary": "#F9A8D4",
            "accent": "#8B5CF6",
            "bg": "#FDF2F8",
            "surface": "#FFFFFF",
            "fg": "#831843",
            "muted-fg": "#9D6382",
            "border": "#FBCFE8",
        },
        "dark": {
            "primary": "#F472B6",
            "secondary": "#F9A8D4",
            "accent": "#A78BFA",
            "bg": "#1A0812",
            "surface": "#2A0F1E",
            "fg": "#FDF2F8",
            "muted-fg": "#D5A9BE",
            "border": "#4C1D34",
        },
    },
    "ceremony-gold": {
        "name": "Ceremony Gold",
        "mood": "romantic pink with elegant gold, occasion, celebratory, refined",
        "light": {
            "primary": "#DB2777",
            "secondary": "#F472B6",
            "accent": "#A16207",
            "bg": "#FDF2F8",
            "surface": "#FFFFFF",
            "fg": "#831843",
            "muted-fg": "#9D6382",
            "border": "#FBCFE8",
        },
        "dark": {
            "primary": "#F472B6",
            "secondary": "#FBCFE8",
            "accent": "#FBBF24",
            "bg": "#180710",
            "surface": "#280E1B",
            "fg": "#FDF2F8",
            "muted-fg": "#D3A6BB",
            "border": "#471B30",
        },
    },
    "trades-blue": {
        "name": "Trades Blue",
        "mood": "dependable blue with urgent orange, practical, on-time, no-nonsense",
        "light": {
            "primary": "#1E40AF",
            "secondary": "#3B82F6",
            "accent": "#EA580C",
            "bg": "#EFF6FF",
            "surface": "#FFFFFF",
            "fg": "#1E3A8A",
            "muted-fg": "#5A6E9B",
            "border": "#BFDBFE",
        },
        "dark": {
            "primary": "#60A5FA",
            "secondary": "#93C5FD",
            "accent": "#FB923C",
            "bg": "#070E1D",
            "surface": "#111A2E",
            "fg": "#EFF6FF",
            "muted-fg": "#A3B4D0",
            "border": "#26355A",
        },
    },
    "authority-navy": {
        "name": "Authority Navy",
        "mood": "deep navy with trust gold, established, serious, senior",
        "light": {
            "primary": "#1E3A8A",
            "secondary": "#1E40AF",
            "accent": "#B45309",
            "bg": "#F8FAFC",
            "surface": "#FFFFFF",
            "fg": "#0F172A",
            "muted-fg": "#64748B",
            "border": "#CBD5E1",
        },
        "dark": {
            "primary": "#93C5FD",
            "secondary": "#60A5FA",
            "accent": "#FBBF24",
            "bg": "#060A14",
            "surface": "#101728",
            "fg": "#F8FAFC",
            "muted-fg": "#94A3B8",
            "border": "#25314C",
        },
    },
    "botanical-green": {
        "name": "Botanical Green",
        "mood": "natural green with floral pink, fresh, hand-made, growing",
        "light": {
            "primary": "#15803D",
            "secondary": "#22C55E",
            "accent": "#EC4899",
            "bg": "#F0FDF4",
            "surface": "#FFFFFF",
            "fg": "#14532D",
            "muted-fg": "#4F7A5F",
            "border": "#BBF7D0",
        },
        "dark": {
            "primary": "#4ADE80",
            "secondary": "#86EFAC",
            "accent": "#F472B6",
            "bg": "#051408",
            "surface": "#0C2413",
            "fg": "#F0FDF4",
            "muted-fg": "#A3C7AF",
            "border": "#1B4029",
        },
    },
    "midnight-slate": {
        "name": "Midnight Slate",
        "mood": "dark slate with a sharp green accent, premium, nocturnal, masculine",
        "light": {
            "primary": "#0F172A",
            "secondary": "#334155",
            "accent": "#15803D",
            "bg": "#F8FAFC",
            "surface": "#FFFFFF",
            "fg": "#0F172A",
            "muted-fg": "#64748B",
            "border": "#CBD5E1",
        },
        "dark": {
            "primary": "#E2E8F0",
            "secondary": "#94A3B8",
            "accent": "#22C55E",
            "bg": "#020617",
            "surface": "#0E1223",
            "fg": "#F8FAFC",
            "muted-fg": "#94A3B8",
            "border": "#334155",
        },
    },
    "studio-ember": {
        "name": "Studio Ember",
        "mood": "energetic orange on charcoal, physical, motivating, high-tempo",
        "light": {
            "primary": "#C2410C",
            "secondary": "#EA580C",
            "accent": "#15803D",
            "bg": "#FFF7ED",
            "surface": "#FFFFFF",
            "fg": "#1F2937",
            "muted-fg": "#6B7280",
            "border": "#FED7AA",
        },
        "dark": {
            "primary": "#F97316",
            "secondary": "#FB923C",
            "accent": "#22C55E",
            "bg": "#111827",
            "surface": "#1F2937",
            "fg": "#F8FAFC",
            "muted-fg": "#94A3B8",
            "border": "#374151",
        },
    },
}

# --- Font pairings --------------------------------------------------------------------
# Google Fonts only, so `css_url` can be embedded directly in the mockup's <head>.

FONT_PAIRS: dict[str, dict] = {
    "classic-elegant": {
        "name": "Classic Elegant",
        "mood": "elegant, timeless, editorial, premium",
        "heading": "Playfair Display",
        "body": "Inter",
        "heading_stack": '"Playfair Display", Georgia, serif',
        "body_stack": '"Inter", system-ui, sans-serif',
        "css_url": "https://fonts.googleapis.com/css2?family=Playfair+Display:wght@500;600;700&family=Inter:wght@300;400;500;600&display=swap",
    },
    "modern-professional": {
        "name": "Modern Professional",
        "mood": "modern, professional, clean, approachable",
        "heading": "Poppins",
        "body": "Open Sans",
        "heading_stack": '"Poppins", system-ui, sans-serif',
        "body_stack": '"Open Sans", system-ui, sans-serif',
        "css_url": "https://fonts.googleapis.com/css2?family=Poppins:wght@500;600;700&family=Open+Sans:wght@300;400;500;600&display=swap",
    },
    "soft-rounded": {
        "name": "Soft Rounded",
        "mood": "soft, rounded, friendly, warm, gentle",
        "heading": "Varela Round",
        "body": "Nunito Sans",
        "heading_stack": '"Varela Round", system-ui, sans-serif',
        "body_stack": '"Nunito Sans", system-ui, sans-serif',
        "css_url": "https://fonts.googleapis.com/css2?family=Varela+Round&family=Nunito+Sans:wght@300;400;600;700&display=swap",
    },
    "luxury-serif": {
        "name": "Luxury Serif",
        "mood": "luxury, high-end, fashion, refined",
        "heading": "Cormorant",
        "body": "Montserrat",
        "heading_stack": '"Cormorant", Georgia, serif',
        "body_stack": '"Montserrat", system-ui, sans-serif',
        "css_url": "https://fonts.googleapis.com/css2?family=Cormorant:wght@500;600;700&family=Montserrat:wght@300;400;500;600&display=swap",
    },
    "luxury-minimalist": {
        "name": "Luxury Minimalist",
        "mood": "luxury, minimalist, sophisticated, high-contrast",
        "heading": "Bodoni Moda",
        "body": "Jost",
        "heading_stack": '"Bodoni Moda", Georgia, serif',
        "body_stack": '"Jost", system-ui, sans-serif',
        "css_url": "https://fonts.googleapis.com/css2?family=Bodoni+Moda:wght@500;600;700&family=Jost:wght@300;400;500;600&display=swap",
    },
    "magazine": {
        "name": "Magazine Style",
        "mood": "magazine, editorial, journalistic, print",
        "heading": "Libre Bodoni",
        "body": "Public Sans",
        "heading_stack": '"Libre Bodoni", Georgia, serif',
        "body_stack": '"Public Sans", system-ui, sans-serif',
        "css_url": "https://fonts.googleapis.com/css2?family=Libre+Bodoni:wght@500;600;700&family=Public+Sans:wght@300;400;500;600&display=swap",
    },
    "startup-bold": {
        "name": "Startup Bold",
        "mood": "bold, modern, confident, dynamic",
        "heading": "Outfit",
        "body": "Rubik",
        "heading_stack": '"Outfit", system-ui, sans-serif',
        "body_stack": '"Rubik", system-ui, sans-serif',
        "css_url": "https://fonts.googleapis.com/css2?family=Outfit:wght@500;600;700&family=Rubik:wght@300;400;500;600&display=swap",
    },
    "grotesk-clean": {
        "name": "Grotesk Clean",
        "mood": "technical, precise, neutral, contemporary",
        "heading": "Space Grotesk",
        "body": "Inter",
        "heading_stack": '"Space Grotesk", system-ui, sans-serif',
        "body_stack": '"Inter", system-ui, sans-serif',
        "css_url": "https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Inter:wght@300;400;500;600&display=swap",
    },
}

# --- Styles ---------------------------------------------------------------------------
# Structural knobs only. Section *content* comes from the brief; the style decides how
# hard-edged, how airy and how loud the page reads.

STYLES: dict[str, dict] = {
    "minimal-clean": {
        "name": "Minimal Clean",
        "mood": "generous whitespace, restrained colour, quiet confidence",
        "vars": {
            "radius": "14px",
            "shadow": "0 1px 3px rgb(0 0 0 / .07)",
            "space": "1",
            "maxw": "1080px",
            "hero-weight": "600",
        },
    },
    "editorial-bold": {
        "name": "Editorial Bold",
        "mood": "huge tight headlines, hard edges, magazine cover energy",
        "vars": {
            "radius": "0px",
            "shadow": "none",
            "space": "1.25",
            "maxw": "1180px",
            "hero-weight": "700",
        },
    },
    "warm-organic": {
        "name": "Warm Organic",
        "mood": "rounded shapes, soft shadows, hand-made warmth",
        "vars": {
            "radius": "26px",
            "shadow": "0 10px 30px rgb(0 0 0 / .09)",
            "space": "1.1",
            "maxw": "1040px",
            "hero-weight": "600",
        },
    },
    "corporate-trust": {
        "name": "Corporate Trust",
        "mood": "tight grid, crisp cards, businesslike and dependable",
        "vars": {
            "radius": "8px",
            "shadow": "0 2px 8px rgb(0 0 0 / .08)",
            "space": ".95",
            "maxw": "1140px",
            "hero-weight": "600",
        },
    },
    "bento-modern": {
        "name": "Bento Modern",
        "mood": "boxy tiles of varying weight, contemporary, dense but ordered",
        "vars": {
            "radius": "20px",
            "shadow": "0 6px 20px rgb(0 0 0 / .10)",
            "space": "1.05",
            "maxw": "1200px",
            "hero-weight": "700",
        },
    },
}

# Fallback when the model picks an id that does not exist. Keyed by the categories
# `render.detect_category` already returns.
CATEGORY_DEFAULTS: dict[str, dict[str, str]] = {
    "restaurant": {
        "style_key": "warm-organic",
        "palette_key": "bakery-warm",
        "font_pair_key": "classic-elegant",
    },
    "dental": {
        "style_key": "minimal-clean",
        "palette_key": "clinical-teal",
        "font_pair_key": "modern-professional",
    },
    "universal": {
        "style_key": "minimal-clean",
        "palette_key": "authority-navy",
        "font_pair_key": "grotesk-clean",
    },
}

# Section types the brief may use, with their permitted layout variants. The first
# variant of each type is the fallback when the model names one that does not exist.
SECTION_VARIANTS: dict[str, tuple[str, ...]] = {
    "hero": ("split", "centered", "full-bleed"),
    "services": ("cards", "list", "numbered"),
    "gallery": ("grid", "strip"),
    "about": ("side-image", "centered-text"),
    "testimonials": ("cards", "quote"),
    "hours_location": ("split", "stacked"),
    "cta": ("banner", "boxed"),
    "contact": ("split", "stacked"),
}

# Which asset slots each section type can fill, and how many images it takes.
SECTION_SLOTS: dict[str, dict[str, int]] = {
    "hero": {"hero_bg": 1, "hero_side": 1},
    "gallery": {"gallery": 6},
    "about": {"about_side": 1},
    "services": {},
    "testimonials": {},
    "hours_location": {},
    "cta": {},
    "contact": {},
}


def get_palette(key: str, category: str = "universal") -> tuple[str, dict]:
    """Return (resolved_key, palette). Falls back to the category default."""
    if key in PALETTES:
        return key, PALETTES[key]
    fallback = CATEGORY_DEFAULTS.get(category, CATEGORY_DEFAULTS["universal"])["palette_key"]
    return fallback, PALETTES[fallback]


def get_font_pair(key: str, category: str = "universal") -> tuple[str, dict]:
    if key in FONT_PAIRS:
        return key, FONT_PAIRS[key]
    fallback = CATEGORY_DEFAULTS.get(category, CATEGORY_DEFAULTS["universal"])["font_pair_key"]
    return fallback, FONT_PAIRS[fallback]


def get_style(key: str, category: str = "universal") -> tuple[str, dict]:
    if key in STYLES:
        return key, STYLES[key]
    fallback = CATEGORY_DEFAULTS.get(category, CATEGORY_DEFAULTS["universal"])["style_key"]
    return fallback, STYLES[fallback]


def catalog_for_prompt() -> str:
    """Compact catalog listing for the brief prompt — ids plus what they feel like."""
    lines = ["STYLES (pick one style_key):"]
    lines += [f"- {k}: {v['name']} — {v['mood']}" for k, v in STYLES.items()]
    lines.append("")
    lines.append("PALETTES (pick one palette_key):")
    lines += [f"- {k}: {v['name']} — {v['mood']}" for k, v in PALETTES.items()]
    lines.append("")
    lines.append("FONT PAIRS (pick one font_pair_key):")
    lines += [
        f"- {k}: {v['heading']} headings / {v['body']} body — {v['mood']}"
        for k, v in FONT_PAIRS.items()
    ]
    lines.append("")
    lines.append("SECTION TYPES (type: allowed variants):")
    lines += [f"- {k}: {', '.join(v)}" for k, v in SECTION_VARIANTS.items()]
    lines.append("")
    lines.append("ASSET SLOTS PER SECTION TYPE (max images):")
    lines += [
        f"- {k}: {', '.join(f'{s} x{n}' for s, n in v.items()) or 'no images'}"
        for k, v in SECTION_SLOTS.items()
    ]
    return "\n".join(lines)
