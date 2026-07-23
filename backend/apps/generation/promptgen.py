"""Step 1 of image generation: write the art-direction prompt for the image model.

An OpenAI vision model is shown the lead's current-site screenshot plus the verified Maps
facts and writes a single, detailed Nano-Banana prompt describing a premium replacement
homepage — the same brief a senior designer would hand a renderer. The design principles
below are distilled from the `ui-ux-pro-max` skill (a Claude Code skill that can't run in a
Celery worker), so its guidance is baked in here at design time, exactly as the old design
catalog was.

Provider-adapter convention: base class, stub no-op default, real client behind the
provider switch. With no key the stub returns None and no image is generated.
"""

from __future__ import annotations

import datetime
import logging

from apps.generation.llm import HumanMessage, SystemMessage, invoke_text
from apps.generation.uiux import recommend

logger = logging.getLogger(__name__)

MAX_TOKENS = 2000

# The overflow rule is mandatory and must reach the image model verbatim, so it is appended
# in code rather than trusted to the LLM to reproduce.
OVERFLOW_RULE = """
CANVAS & OVERFLOW RULE
- Target canvas: 9:16 vertical image.
- The ENTIRE site — from the top nav to the very bottom of the footer — MUST fit inside this
  one image. Never crop, never cut off the bottom, never stop mid-page. If the full page is
  taller than 9:16, split it into vertical panels and place them SIDE BY SIDE, left-to-right,
  on the same image: the page continues in the next column exactly where the previous one
  ended (like reading a tall page cut into strips). Each panel is the same width; fill
  column 1 top-to-bottom, then continue in column 2, then column 3 if needed. Add as many
  columns as it takes for the whole page to fit.
- Columns are EXACTLY EQUAL WIDTH. For two columns split the image exactly 50/50 with the
  divider dead-centre; for three columns use exact thirds. Never uneven columns.
- Panels are seamless slices of ONE continuous website (same nav at top of column 1 only,
  same footer at bottom of the last column) — NOT separate pages or repeated headers.
- Thin 8px cream gutter between columns so the split reads cleanly. Keep every column the
  same visual scale and alignment."""

SYSTEM_PROMPT = """You are a world-class art director. You write a single prompt for an AI \
image model (Nano Banana / Gemini) that will render a photorealistic, full-page DESKTOP \
website homepage MOCKUP for a small local business. The rendered site must look like a \
€12,000 design-studio build — restrained, editorial, expensive — NOT a template.

You are shown the business's CURRENT website screenshot (if any) and its verified facts.
Study the screenshot to learn the trade, the real content and the assets, then design a
BETTER site — do not copy the old layout.

Apply these design principles (do not name them in the output, express them as concrete
art direction):
- A deliberate type scale: one large, tight, confident serif headline; comfortable body
  (17-19px); generous line-height. Pair a characterful display serif with a clean sans.
- Real vertical rhythm and generous whitespace; sections breathe (~120px padding). A
  centred ~1200px content column with consistent gutters.
- FOLLOW THE CHOSEN DESIGN SYSTEM given in the facts below — its style direction, its font
  pair and its palette are the backbone of THIS site. Build the page in that style; do NOT
  fall back to a generic neutral editorial look. Each business must look distinct.
- PRIMARY / BRAND COLOUR COMES FROM THE SOURCE SITE: when a current-site screenshot is
  provided, derive the dominant primary/brand colour from it (the logo and hero colours) and
  make that the site's primary colour. Use the design-system palette hexes for the SECONDARY,
  accent and support colours and overall harmony only. If there is no screenshot, use the
  design-system palette as-is. Keep high, AA-accessible contrast either way.
- Considered details: slim sticky nav, a strong hero, ONE clear call-to-action, hairline
  rules or soft shadows as the chosen style dictates, consistent corner radius.
- Cinematic, moody, low-key photography with natural light and shallow depth of field —
  real-looking food/interior/work shots, not stock clichés. People ARE welcome where the
  trade calls for them (models, staff, portraits) — but they must be NEW, generic, fictional
  people, never the likeness of a real person copied from the reference screenshot.
- Structure that fits the trade: follow the design system's SECTION ORDER when one is given,
  otherwise nav → hero → about → services/menu → gallery → social proof → hours & location →
  contact/CTA → footer. Vary the section set and order to suit THIS trade (a restaurant, a
  law firm and a salon should not share the same skeleton). Show social proof only from the
  REAL Google rating, never invented reviews. Drop any section with no real material.

Rules:
- Use the verified facts VERBATIM (exact name, phone, address, hours, rating). Never invent
  a phone, price, award, year, or testimonial.
- ALL on-page copy you specify must be written in the business's language (given below).
  The art-direction directives themselves stay in English.

GOOGLE RATING & REVIEWS — COMPLIANCE (follow exactly, these rules override style):
- Only ever show the rating if a Google rating is given in the facts, and show the exact
  number and count as given. If no rating is given, DROP the social-proof section entirely.
- Describe it as a rating/reviews "on Google" (in the page's language, e.g. Polish "opinie
  w Google", "ocena w Google"). NEVER phrase it as if the rating is issued by, owned by,
  awarded by, endorsed by, verified by, or "visible in" Google, and never as a Google badge
  or seal of quality. Do NOT use the Google logo, Google wordmark, or Google brand colours.
  Forbidden phrasings and their equivalents in any language: "rating by Google", "Google
  rating" (as a title/badge), "Ocena widoczna w Google", "opinii Google" used as a
  possessive. Prefer neutral forms like "4.8 · 94 opinie w Google".
- Whenever the aggregate rating or review count is shown, add an "as of <date>" qualifier in
  the page's language using TODAY'S DATE from the facts (e.g. Polish "stan na <date>",
  German "Stand: <date>"). This is required by Google's rating-display rules.
- Do NOT specify any review or testimonial quote text — real reviews need the author's
  consent and invented ones are misleading. Show only the numeric rating and star icons.
- Keep all social proof truthful and non-deceptive: no invented counts, badges, trust
  seals, "award-winning" claims, or fabricated endorsements.

PEOPLE & THE REFERENCE IMAGE (avoids the image model's safety filter blocking the render):
- The current-site screenshot is a REFERENCE for layout, structure, brand and colour ONLY.
  Depicting people is fine and often desirable, but the downstream renderer must invent NEW,
  generic, fictional people — it must NOT reproduce, edit, or recreate the likeness of any
  real person shown in that screenshot.
- So instruct it explicitly: render fresh fictional models/staff appropriate to the trade;
  do NOT copy the faces or identity of anyone from the reference. The reference informs
  layout and mood, not who appears in the photos.
- Output ONLY the image prompt as plain text, in this exact section structure, no preamble,
  no code fences, no commentary:

Design a single, tall, full-page DESKTOP website homepage mockup ... [one or two sentences]

BRAND
- ... (name, trade, city, verified contact line, "All on-page copy in <LANGUAGE>.")

ART DIRECTION
- Palette: ... (concrete hex values)
- Typography: ...
- Layout & whitespace: ...
- Photography: ...

PAGE STRUCTURE (top to bottom)
1. ...
(number every section, with the real copy in the business's language)

AVOID: cookie/consent banners, pop-ups, lorem ipsum, emoji, stock-photo clichés, garish
colour, cluttered layout, low-contrast gray-on-gray text, generic template look, watermarks,
the Google logo/wordmark/brand colours, review-quote text, invented badges or trust seals,
and photorealistic close-up faces of identifiable real people.

Do NOT write the CANVAS & OVERFLOW RULE yourself — it is appended automatically."""


def _facts(lead: dict) -> str:
    parts = [
        "VERIFIED BUSINESS FACTS (use verbatim):",
        f"- Name: {lead.get('name', '')}",
        f"- Category/trade: {lead.get('place_type', '')}",
        f"- Address: {lead.get('address', '')}",
        f"- Phone: {lead.get('phone', '')}",
        f"- Hours: {lead.get('hours', '')}",
    ]
    if lead.get("reviews_average"):
        parts.append(
            f"- Google rating: {lead['reviews_average']} from {lead.get('reviews_count', 0)} "
            "reviews (show it compliantly per the GOOGLE RATING rules; add the 'as of' date)"
        )
    parts.append(f"- Today's date (for any 'as of' rating qualifier): {datetime.date.today():%Y-%m-%d}")
    parts.append(f"- Language for all on-page copy: {lead.get('language', 'en')}")

    ds = lead.get("design_system")
    if ds:
        pal = ds.get("palette", {})
        hexes = ", ".join(f"{k} {v}" for k, v in pal.items() if v)
        parts.append(
            "\nCHOSEN DESIGN SYSTEM (build the page in THIS direction — do not default to a "
            "generic editorial look):"
        )
        parts.append(f"- Style: {ds.get('style_name', '')} — {ds.get('style_keywords', '')}")
        if ds.get("style_effects"):
            parts.append(f"- Signature effects: {ds['style_effects']}")
        if hexes:
            parts.append(
                f"- Palette for secondary/accent/support colours & harmony (take the PRIMARY "
                f"brand colour from the source screenshot instead): {hexes}"
            )
        if ds.get("heading_font") or ds.get("body_font"):
            parts.append(
                f"- Fonts: {ds.get('heading_font', '')} for headings / "
                f"{ds.get('body_font', '')} for body — {ds.get('type_mood', '')}"
            )
        if ds.get("section_order"):
            parts.append(f"- Suggested section order: {ds['section_order']}")

    if not lead.get("has_screenshot"):
        parts.append(
            "\nNo current-site screenshot is available. Design from the facts alone: a "
            "striking, typographic, photography-led page appropriate to the trade."
        )
    return "\n".join(parts)


class PromptClient:
    def write_prompt(self, lead: dict, screenshot_url: str | None) -> str | None:
        return None


class StubPromptClient(PromptClient):
    """No-op default: with no provider configured, no prompt (and so no image) is produced."""


class OpenAIPromptClient(PromptClient):
    def write_prompt(self, lead: dict, screenshot_url: str | None) -> str | None:
        content: list[dict] = [{"type": "text", "text": _facts(lead)}]
        if screenshot_url:
            # The analysis screenshot lives in R2 — the vision model reads it by URL, so no
            # bytes need to be downloaded here.
            content.append({"type": "image_url", "image_url": {"url": screenshot_url}})
        return invoke_text(
            [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=content)],
            max_tokens=MAX_TOKENS,
        )


def get_prompt_client() -> PromptClient:
    return OpenAIPromptClient()


def _ds_query(lead: dict) -> str:
    """Build the design-system lookup query from the business trade (+ name for variety)."""
    return " ".join(p for p in (lead.get("place_type", ""), lead.get("name", "")) if p).strip()


def build_prompt(
    lead: dict, screenshot_url: str | None, client: PromptClient | None = None
) -> str | None:
    """Pick a design system for the business, write the prompt, append the overflow rule."""
    client = client or get_prompt_client()
    # A concrete style + palette + font pair from the vendored ui-ux-pro-max catalog, so
    # different trades render as distinctly different sites instead of one baked aesthetic.
    lead = {**lead, "design_system": recommend(_ds_query(lead))}
    body = client.write_prompt(lead, screenshot_url)
    if not body:
        return None
    return body.rstrip() + "\n" + OVERFLOW_RULE
