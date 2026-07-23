"""Write the offer email's prose in the recipient's own language.

The email frame (layout, screenshot, unsubscribe) stays fixed; only the sentences and the
analysis-issue bullets are rewritten in the business's local language. Runs through the
shared LangChain (OpenAI) helper; with no API key it returns None and the email falls back
to its English template.

Returns a small strict-JSON block, so the model never touches markup.
"""

from __future__ import annotations

import json
import logging

from apps.generation.llm import HumanMessage, invoke_text

logger = logging.getLogger(__name__)

_PROMPT = """You are writing a short, warm cold-outreach email. You have redesigned this
local business's website and want to show them the improved design. Write ENTIRELY in this
language: {language}.

Business: {business}
Has an existing website: {has_website}

The message: you improved the design of their website and would like to show them how it
could look. Do NOT list problems or criticise their current site — lead with the improved
design. Below the intro an image of the new homepage design is shown.

Return STRICT JSON only, no prose, no code fences. EVERY value must be written in
{language} (including the greeting and sign-off — do not leave them in English):
{{"subject": "...", "greeting": "a natural greeting to the business, in {language}",
"intro": "one or two sentences saying you improved the design of their site and want to
show them", "homepage_intro": "one short line introducing the homepage design image below",
"closing": "one or two sentences offering to help / put it live, asking them to reply",
"signoff": "a natural sign-off in {language}, e.g. the local equivalent of 'Best,'"}}

Keep it natural and non-pushy, like a real freelancer wrote it. No emojis."""

# Languages the site already localises; only translate for these (English uses the template).
SUPPORTED = {"de", "pl", "ru", "uk", "tr", "fr", "es", "it", "nl"}


def _parse(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        logger.warning("Email copy reply was not valid JSON: %s", text[:200])
        return None
    if not obj.get("subject") or not obj.get("intro"):
        return None
    return obj


def generate_email_copy(*, business: str, language: str, has_website: bool) -> dict | None:
    """Localised email copy, or None to fall back to the English template.

    None whenever the language is English/unsupported, no API key is set, or the call fails
    — the caller then renders the template as before.
    """
    if language in ("", "en") or language not in SUPPORTED:
        return None
    prompt = _PROMPT.format(
        language=language,
        business=business,
        has_website="yes" if has_website else "no",
    )
    text = invoke_text([HumanMessage(content=prompt)], max_tokens=900, json_mode=True)
    return _parse(text) if text else None
