"""The single AI call of the `ai_brand` tier: decide the design, structure and copy.

The model is shown the lead's existing site as page tiles plus thumbnails of the real
asset files that were downloaded from it, and is asked to return a strict JSON brief. It
never writes markup — `render_brief` turns the brief into HTML deterministically, so a
bad reply can produce a weak design but not a broken page.

Provider-adapter convention as everywhere else: base class, stub no-op default, real
client behind a settings switch. With no API key the stub returns None and generation
falls back to the category template.
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field

import requests
from django.conf import settings

from apps.generation.design_catalog import (
    CATEGORY_DEFAULTS,
    SECTION_SLOTS,
    SECTION_VARIANTS,
    catalog_for_prompt,
    get_font_pair,
    get_palette,
    get_style,
)

logger = logging.getLogger(__name__)

MAX_TEXT_DUMP = 6000
MAX_TILES = 8

# Used when GENERATION_LLM_MODEL is unset, so switching provider doesn't silently send a
# Claude model id to OpenAI (or the reverse) and fail every call.
DEFAULT_MODELS = {"anthropic": "claude-sonnet-5", "openai": "gpt-4o"}


# Model-id prefixes that betray a provider mismatch — an existing .env carrying a Claude
# model id is easy to miss after switching GENERATION_LLM_PROVIDER to openai.
_MODEL_OWNERS = {"claude": "anthropic", "gpt": "openai", "o1": "openai", "o3": "openai"}


def resolve_model(provider: str) -> str:
    model = getattr(settings, "GENERATION_LLM_MODEL", "")
    if not model:
        return DEFAULT_MODELS.get(provider, "")
    for prefix, owner in _MODEL_OWNERS.items():
        if model.lower().startswith(prefix) and owner != provider:
            logger.warning(
                "GENERATION_LLM_MODEL=%r looks like a %s model but the provider is %s; "
                "the call will fail. Clear GENERATION_LLM_MODEL to use the provider default.",
                model,
                owner,
                provider,
            )
            break
    return model


@dataclass
class BriefResult:
    style_key: str = ""
    palette_key: str = ""
    font_pair_key: str = ""
    lang: str = ""
    sections: list[dict] = field(default_factory=list)
    rationale: str = ""
    substitutions: list[str] = field(default_factory=list)
    raw_response: str = ""
    model: str = ""
    valid: bool = False


SYSTEM_PROMPT = """You are a senior web designer rebuilding a small local business's website.

You are shown, in order:
1. Screenshot tiles of the business's CURRENT website, top to bottom (if it has one).
2. Thumbnails of image files downloaded from that site, each labelled `asset:<id>`.
3. The current site's text, its verified contact details, and a design catalogue.

Your job is to design a BETTER replacement page for the same business — not to copy the
old one. Keep what is true about the business (what they do, their services, their name,
their character) and discard the old site's dated layout and styling.

Rules:
- Reuse the real photos where they genuinely fit. A photo of the interior belongs in a
  hero or gallery, a document scan or a stock cliche belongs nowhere. Leaving a slot
  empty is better than filling it with a bad image.
- Never invent facts. No made-up awards, prices, years in business, or reviews. The
  `reviews` section shows only the real Google rating we pass you — never write fake quotes.
- Only add a `team` section if the real site clearly shows named staff; put each person in
  `items` (title = name, body = role). Never invent people.
- Reuse the real photos where they genuinely fit. A photo of the interior belongs in a
  hero or gallery, a staff portrait in `team`; a document scan or stock cliche belongs
  nowhere. Leaving a slot empty is better than filling it with a bad image.
- Write ALL copy in the language of the business's country (told to you below). Concrete
  and specific, no marketing filler. Report that language as a two-letter `lang` code —
  field labels on the page are rendered in it, so a German page with `lang: "en"` comes
  out half-English.
- Pick the style and font pair that suit THIS business and trade. (The page colours are
  taken from the site's own palette automatically — you do not need to match palette_key
  exactly, but still provide a reasonable one.)

Reply with STRICT JSON only. No prose, no code fences:
{"style_key": "...", "palette_key": "...", "font_pair_key": "...", "lang": "de",
 "rationale": "one or two sentences on why this direction",
 "sections": [{"type": "hero", "variant": "split", "heading": "...", "kicker": "...",
               "body": "...", "cta": "...", "items": [{"title": "...", "body": "..."}],
               "assets": {"hero_side": 3}}]}

`kicker` is a short eyebrow label above the heading. `items` is for services and team
sections. `assets` maps a slot name to an asset id. Order the sections as they should
appear down the page — typically hero, about, services, team, gallery, reviews,
hours_location, cta."""


class BriefClient:
    def build(self, payload: dict) -> BriefResult | None:
        return None


class StubBriefClient(BriefClient):
    """No-op default: signals the caller to fall back to the category template."""


class AnthropicBriefClient(BriefClient):
    """Send tiles + asset thumbnails to Claude, parse a JSON design brief."""

    def build(self, payload: dict) -> BriefResult | None:
        key = settings.ANTHROPIC_API_KEY
        if not key:
            logger.warning("ANTHROPIC_API_KEY not set; skipping design brief")
            return None

        model = resolve_model("anthropic")
        try:
            resp = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 4096,
                    "system": SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": _blocks(payload, "anthropic")}],
                },
                timeout=120,
            )
            if resp.status_code != 200:
                logger.warning("Anthropic HTTP %s: %s", resp.status_code, resp.text[:200])
                return None
            blocks = resp.json().get("content", [])
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            result = _parse(text)
            if result is not None:
                result.model = model
            return result
        except Exception:
            logger.exception("Design brief request failed")
            return None


class OpenAIBriefClient(BriefClient):
    """Same call against OpenAI chat completions, with JSON mode forced on.

    The system prompt already demands strict JSON; `response_format` makes the API enforce
    it, so `_parse` rarely has to dig a JSON object out of surrounding prose.
    """

    def build(self, payload: dict) -> BriefResult | None:
        key = settings.OPENAI_API_KEY
        if not key:
            logger.warning("OPENAI_API_KEY not set; skipping design brief")
            return None

        model = resolve_model("openai")
        try:
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    # Newer OpenAI models (gpt-5, o-series) reject max_tokens and require
                    # max_completion_tokens; gpt-4o accepts the newer name too.
                    "max_completion_tokens": 4096,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": _blocks(payload, "openai")},
                    ],
                },
                timeout=120,
            )
            if resp.status_code != 200:
                logger.warning("OpenAI HTTP %s: %s", resp.status_code, resp.text[:200])
                return None
            text = resp.json()["choices"][0]["message"]["content"]
            result = _parse(text)
            if result is not None:
                result.model = model
            return result
        except Exception:
            logger.exception("Design brief request failed")
            return None


def _image_block(data: bytes, media_type: str, provider: str) -> dict:
    """One image, in whichever shape the provider's API expects."""
    encoded = base64.b64encode(data).decode("ascii")
    if provider == "openai":
        return {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{encoded}"}}
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": media_type, "data": encoded},
    }


def _blocks(payload: dict, provider: str) -> list[dict]:
    """Page tiles top to bottom, then labelled asset thumbnails, then the text payload.

    Order matters: the model reads the site first, then learns which real image files it
    may place, then gets the verified facts and the catalogue it must choose from.
    """
    blocks: list[dict] = []
    for png in payload.get("tiles", [])[:MAX_TILES]:
        blocks.append(_image_block(png, "image/png", provider))
    for asset in payload.get("assets", []):
        blocks.append({"type": "text", "text": f"asset:{asset['id']} ({asset['kind']})"})
        if asset.get("thumbnail"):
            blocks.append(_image_block(asset["thumbnail"], "image/jpeg", provider))
    blocks.append({"type": "text", "text": _text_payload(payload)})
    return blocks


def _text_payload(payload: dict) -> str:
    lead = payload.get("lead", {})
    parts = [
        "BUSINESS (verified facts — use these for contact details, never the screenshot):",
        f"- Name: {lead.get('name', '')}",
        f"- Category: {lead.get('place_type', '')}",
        f"- Address: {lead.get('address', '')}",
        f"- Phone: {lead.get('phone', '')}",
        f"- Hours: {lead.get('hours', '')}",
    ]
    if lead.get("reviews_average"):
        parts.append(
            f"- Google rating: {lead['reviews_average']} from {lead.get('reviews_count', 0)} reviews"
        )
    if lead.get("language"):
        parts.append(
            f"\nWrite ALL copy in this language (the business's country): {lead['language']}. "
            f'Report it as "lang": "{lead["language"]}".'
        )
    if not payload.get("tiles"):
        parts.append(
            "\nThis business has NO existing website. Design from the facts above alone, "
            "and use no photo slots — build a typographic, colour-driven page."
        )
    text_dump = (payload.get("text_dump") or "").strip()
    if text_dump:
        parts.append("\nCURRENT SITE TEXT (authoritative for service names and prices):")
        parts.append(text_dump[:MAX_TEXT_DUMP])
    parts.append("\nDESIGN CATALOGUE:")
    parts.append(catalog_for_prompt())
    return "\n".join(parts)


def _parse(content: str) -> BriefResult | None:
    """Parse the model's JSON reply, tolerating code fences and surrounding prose."""
    text = (content or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        logger.warning("Brief reply had no JSON object: %s", text[:200])
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        logger.warning("Brief reply was not valid JSON: %s", text[:200])
        return None
    return BriefResult(
        style_key=str(obj.get("style_key", "")),
        palette_key=str(obj.get("palette_key", "")),
        font_pair_key=str(obj.get("font_pair_key", "")),
        lang=str(obj.get("lang", "")).lower()[:5],
        sections=obj.get("sections") or [],
        rationale=str(obj.get("rationale", "")),
        raw_response=content,
    )


def validate(result: BriefResult, *, category: str, asset_ids: set[int]) -> BriefResult:
    """Force the reply into something renderable, recording every correction.

    A hallucinated palette id or an invented section type must degrade the design, never
    fail the job — so unknown keys fall back to the category default and unknown sections
    are dropped.
    """
    subs: list[str] = []

    style_key, _ = get_style(result.style_key, category)
    if style_key != result.style_key:
        subs.append(f"style '{result.style_key}' unknown → '{style_key}'")
    palette_key, _ = get_palette(result.palette_key, category)
    if palette_key != result.palette_key:
        subs.append(f"palette '{result.palette_key}' unknown → '{palette_key}'")
    font_pair_key, _ = get_font_pair(result.font_pair_key, category)
    if font_pair_key != result.font_pair_key:
        subs.append(f"font pair '{result.font_pair_key}' unknown → '{font_pair_key}'")

    clean_sections: list[dict] = []
    for raw in result.sections:
        if not isinstance(raw, dict):
            continue
        stype = str(raw.get("type", ""))
        variants = SECTION_VARIANTS.get(stype)
        if variants is None:
            subs.append(f"dropped unknown section type '{stype}'")
            continue
        variant = str(raw.get("variant", ""))
        if variant not in variants:
            subs.append(f"section '{stype}' variant '{variant}' unknown → '{variants[0]}'")
            variant = variants[0]

        allowed_slots = SECTION_SLOTS.get(stype, {})
        assets: dict[str, list[int]] = {}
        for slot, value in (raw.get("assets") or {}).items():
            if slot not in allowed_slots:
                subs.append(f"section '{stype}' slot '{slot}' not allowed → dropped")
                continue
            ids = value if isinstance(value, list) else [value]
            kept = [int(i) for i in ids if isinstance(i, (int, str)) and str(i).isdigit()]
            kept = [i for i in kept if i in asset_ids][: allowed_slots[slot]]
            if len(kept) < len(ids):
                subs.append(f"section '{stype}' slot '{slot}' referenced missing assets")
            if kept:
                assets[slot] = kept

        items = [
            {"title": str(i.get("title", "")), "body": str(i.get("body", ""))}
            for i in (raw.get("items") or [])
            if isinstance(i, dict)
        ]

        clean_sections.append(
            {
                "type": stype,
                "variant": variant,
                "kicker": str(raw.get("kicker", "")),
                "heading": str(raw.get("heading", "")),
                "body": str(raw.get("body", "")),
                "cta": str(raw.get("cta", "")),
                "items": items,
                "assets": assets,
            }
        )

    return BriefResult(
        style_key=style_key,
        palette_key=palette_key,
        font_pair_key=font_pair_key,
        lang=result.lang,
        sections=clean_sections,
        rationale=result.rationale,
        substitutions=subs,
        raw_response=result.raw_response,
        model=result.model,
        valid=bool(clean_sections),
    )


def get_brief_client() -> BriefClient:
    provider = getattr(settings, "GENERATION_LLM_PROVIDER", "stub").lower()
    if provider == "anthropic":
        return AnthropicBriefClient()
    if provider == "openai":
        return OpenAIBriefClient()
    return StubBriefClient()


def build_brief(
    payload: dict, *, category: str, asset_ids: set[int], client: BriefClient | None = None
) -> BriefResult | None:
    """Run the AI call and validate the reply. None only when the client yields nothing."""
    client = client or get_brief_client()
    try:
        result = client.build(payload)
    except Exception:
        logger.exception("Brief client raised")
        return None
    if result is None:
        return None
    return validate(result, category=category, asset_ids=asset_ids)


def default_brief_keys(category: str) -> dict[str, str]:
    return CATEGORY_DEFAULTS.get(category, CATEGORY_DEFAULTS["universal"])
