"""AI visual design scoring (plan stage 2, visual half).

Screenshots the lead's live site and asks a vision model to rate its *design* — the
half the HTML heuristics in `scoring.py` can't see. Independent of the heuristic score:
`Lead.design_*` fields sit next to `Lead.site_*`.

Follows the project's provider-adapter convention: `VisionClient` base + `StubVisionClient`
no-op default + real `OpenAIVisionClient` (through the shared LangChain helper). With no API
key the stub is used and the design fields stay null, so the pipeline and tests run keyless.
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field

from django.conf import settings

# `homepage_url` is re-exported: it lives with the capture code both callers share, but
# analysis has always referred to it from here.
from apps.generation.capture import capture_page, homepage_url  # noqa: F401
from apps.generation.llm import HumanMessage, invoke_text

logger = logging.getLogger(__name__)

# A page is scored on every tile, but a pathological page shouldn't cost unbounded tokens.
MAX_REVIEW_TILES = 8


@dataclass
class DesignReport:
    score: int | None
    notes: list[str] = field(default_factory=list)
    summary: str = ""
    #: URL actually shot (the homepage, see `homepage_url`).
    url: str = ""
    #: Full-page PNG kept so the dashboard can show what the score was derived from.
    #: Present even when the AI half fails.
    screenshot: bytes | None = None
    #: The tiles actually sent to the vision model (see `apps.generation.capture`).
    tiles: list[bytes] = field(default_factory=list)
    #: Verbatim model reply + model id, for auditing an odd score.
    raw_response: str = ""
    model: str = ""


class VisionClient:
    def review(self, tiles: list[bytes], context: dict) -> DesignReport | None:
        return None


class StubVisionClient(VisionClient):
    """No-op default: signals no AI design review is available."""


class OpenAIVisionClient(VisionClient):
    """Send the page tiles to OpenAI GPT-4o vision, parse a JSON design report."""

    PROMPT = (
        "You are a senior web designer assessing the visual design quality of this website. "
        "The images are consecutive slices of ONE page, top to bottom — study them in order "
        "and judge the ENTIRE page as a single composition, not screen by screen.\n\n"
        "Weigh these, in order of importance:\n"
        "1. Overall impression & cohesion — does the whole page read as one intentional, "
        "professionally designed site, or as a cheap template / dated / thrown together? "
        "First-impression credibility.\n"
        "2. Structure & information hierarchy — is the page organised into clear, logical "
        "sections with a strong hero and sensible order? Is spacing and vertical rhythm "
        "consistent, is content aligned to a grid, does the eye flow naturally?\n"
        "3. Header / navigation — is there a proper header with clear branding and usable "
        "navigation? Does it look modern and well-proportioned, or missing/cluttered/broken?\n"
        "4. Footer — is there a real, complete footer (contact, hours, links, legal) that "
        "closes the page well, or is it absent/thin/messy?\n"
        "5. Typography, colour, imagery and visual modernity across the whole page.\n\n"
        "A site that is only a hero with no real structure, no proper header, or no footer "
        "must score LOW even if the hero photo looks nice. Reserve high scores for pages that "
        "are cohesive top to bottom with a strong header AND footer. This is a routine "
        "design-quality assessment. Give a numeric score from 0 (poor) to 100 (excellent) "
        "and brief, objective observations that reference the criteria above.\n"
        "Reply with STRICT JSON only, no prose, no code fences:\n"
        '{"score": <0-100 integer>, "notes": ["short observation", ...], '
        '"summary": "one-line overall impression"}'
    )

    def review(self, tiles: list[bytes], context: dict) -> DesignReport | None:
        if not tiles:
            return None
        biz = context.get("name", "") if context else ""
        parts: list[dict] = [{"type": "text", "text": f"{self.PROMPT}\n\nBusiness: {biz}"}]
        for tile in tiles[:MAX_REVIEW_TILES]:
            data_url = "data:image/png;base64," + base64.b64encode(tile).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": data_url}})
        content = invoke_text([HumanMessage(content=parts)], max_tokens=500)
        if not content:
            return None
        report = _parse_report(content)
        if report is not None:
            report.raw_response = content
            report.model = settings.OPENAI_MODEL
        return report


def _parse_report(content: str) -> DesignReport | None:
    """Parse the model's JSON reply, tolerating code fences / surrounding text."""
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{") :] if "{" in text else text
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        logger.warning("Design review reply had no JSON object: %s", content[:200])
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        logger.warning("Design review reply not valid JSON: %s", content[:200])
        return None
    raw_score = obj.get("score")
    score = int(raw_score) if isinstance(raw_score, (int, float)) else None
    notes = [str(n) for n in obj.get("notes", []) if str(n).strip()]
    summary = str(obj.get("summary", "")).strip()
    return DesignReport(score=score, notes=notes, summary=summary)


def get_vision_client() -> VisionClient:
    return OpenAIVisionClient() if settings.OPENAI_API_KEY else StubVisionClient()


def review_design(
    url: str, context: dict | None = None, client: VisionClient | None = None
) -> DesignReport | None:
    """Capture the homepage of `url` end to end and score its design.

    The model sees the whole page as tiles, not just the first screen — a site whose fold
    looks fine and whose body is a mess should not score well.

    Returns None only when the capture itself fails. If the capture succeeds but the vision
    client yields nothing (no API key, bad reply), a report with `score=None` and the images
    attached comes back — they are still worth storing and showing.
    """
    target = homepage_url(url)
    capture = capture_page(target)
    if capture is None:
        return None
    client = client or get_vision_client()
    try:
        report = client.review(capture.tiles, context or {})
    except Exception:
        logger.exception("Design review client raised for %s", target)
        report = None
    if report is None:
        report = DesignReport(score=None)
    report.url = target
    report.screenshot = capture.full_png
    report.tiles = capture.tiles
    return report
