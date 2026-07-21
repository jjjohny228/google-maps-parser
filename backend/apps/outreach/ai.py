"""Write the offer email's prose in the recipient's own language.

The email frame (layout, screenshot, unsubscribe) stays fixed; only the sentences and the
analysis-issue bullets are rewritten in the business's local language. Provider-adapter
convention as elsewhere: stub default returns None, so with no model configured the email
falls back to its English template. Reuses the generation LLM settings.

Returns a small strict-JSON block, so the model never touches markup.
"""

from __future__ import annotations

import json
import logging

import requests
from django.conf import settings

from apps.generation.brief import resolve_model

logger = logging.getLogger(__name__)

_PROMPT = """You are writing a short, warm cold-outreach email offering to build a small
local business a new website. Write ENTIRELY in this language: {language}.

Business: {business}
Has an existing website: {has_website}
Problems found on their current online presence (translate these into {language}, keep them
concrete and specific — do not invent new ones):
{issues}

Return STRICT JSON only, no prose, no code fences. EVERY value must be written in
{language} (including the greeting and sign-off — do not leave them in English):
{{"subject": "...", "greeting": "a natural greeting to the business, in {language}",
"intro": "one or two sentences that lead into the problems", "issues": ["translated
problem 1", ...], "homepage_intro": "one line introducing the fresh homepage preview",
"closing": "one or two sentences offering to help, asking them to reply",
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
    obj["issues"] = [str(i) for i in obj.get("issues", []) if str(i).strip()]
    return obj


def _openai(prompt: str) -> dict | None:
    key = settings.OPENAI_API_KEY
    if not key:
        return None
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "model": resolve_model("openai"),
            "max_completion_tokens": 900,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=60,
    )
    if resp.status_code != 200:
        logger.warning("OpenAI email copy HTTP %s: %s", resp.status_code, resp.text[:200])
        return None
    return _parse(resp.json()["choices"][0]["message"]["content"])


def _anthropic(prompt: str) -> dict | None:
    key = settings.ANTHROPIC_API_KEY
    if not key:
        return None
    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": resolve_model("anthropic"),
            "max_tokens": 900,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=60,
    )
    if resp.status_code != 200:
        logger.warning("Anthropic email copy HTTP %s: %s", resp.status_code, resp.text[:200])
        return None
    blocks = resp.json().get("content", [])
    return _parse("".join(b.get("text", "") for b in blocks if b.get("type") == "text"))


def generate_email_copy(
    *, business: str, issues: list[str], language: str, has_website: bool
) -> dict | None:
    """Localised email copy, or None to fall back to the English template.

    None whenever the language is English/unsupported, no provider is configured, or the
    call fails — the caller then renders the template as before.
    """
    if language in ("", "en") or language not in SUPPORTED:
        return None
    provider = getattr(settings, "GENERATION_LLM_PROVIDER", "stub").lower()
    prompt = _PROMPT.format(
        language=language,
        business=business,
        has_website="yes" if has_website else "no",
        issues="\n".join(f"- {i}" for i in issues) or "- (none found)",
    )
    try:
        if provider == "openai":
            return _openai(prompt)
        if provider == "anthropic":
            return _anthropic(prompt)
    except Exception:
        logger.exception("Email copy generation failed")
    return None
