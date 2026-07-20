"""AI adapter for the `ai_build` tier, where the model writes raw HTML itself.

The stub client is the default and returns None, so `generate_mockup` transparently falls
back to the tier-1 template renderer. The `ai_brand` tier does not come through here — its
model call lives in `brief.py`, because it returns a design brief rather than markup.
"""

from __future__ import annotations

import logging

import requests
from django.conf import settings

from apps.generation.brief import resolve_model

logger = logging.getLogger(__name__)


class LLMClient:
    def generate_site_html(self, context: dict) -> str | None:
        return None


class StubLLMClient(LLMClient):
    """No-op: signals the caller to fall back to the template renderer."""


PROMPT = (
    "Build a single, self-contained, responsive HTML page (inline CSS, no external JS) "
    "for this local business. Modern-minimalist style, light/dark aware, accessible, one "
    "clear call-to-action. Return ONLY the HTML.\n\n"
)


def _prompt(context: dict) -> str:
    return (
        PROMPT + f"Business: {context.get('name')}\nCategory: {context.get('category_label')}\n"
        f"Phone: {context.get('phone')}\nAddress: {context.get('address')}\n"
        f"Tagline: {context.get('tagline')}"
    )


class AnthropicLLMClient(LLMClient):
    def generate_site_html(self, context: dict) -> str | None:
        key = settings.ANTHROPIC_API_KEY
        if not key:
            logger.warning("ANTHROPIC_API_KEY not set; falling back to template")
            return None
        prompt = _prompt(context)
        try:
            resp = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": resolve_model("anthropic"),
                    "max_tokens": 4096,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=60,
            )
            if resp.status_code != 200:
                logger.warning("Anthropic HTTP %s: %s", resp.status_code, resp.text[:200])
                return None
            blocks = resp.json().get("content", [])
            html = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            return html or None
        except Exception:
            logger.exception("Anthropic HTML generation failed")
            return None


class OpenAILLMClient(LLMClient):
    def generate_site_html(self, context: dict) -> str | None:
        key = settings.OPENAI_API_KEY
        if not key:
            logger.warning("OPENAI_API_KEY not set; falling back to template")
            return None
        try:
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": resolve_model("openai"),
                    # gpt-5 / o-series require max_completion_tokens; gpt-4o accepts it too.
                    "max_completion_tokens": 4096,
                    "messages": [{"role": "user", "content": _prompt(context)}],
                },
                timeout=60,
            )
            if resp.status_code != 200:
                logger.warning("OpenAI HTTP %s: %s", resp.status_code, resp.text[:200])
                return None
            html = resp.json()["choices"][0]["message"]["content"].strip()
            return html or None
        except Exception:
            logger.exception("OpenAI HTML generation failed")
            return None


def get_llm_client() -> LLMClient:
    provider = getattr(settings, "GENERATION_LLM_PROVIDER", "stub").lower()
    if provider == "anthropic":
        return AnthropicLLMClient()
    if provider == "openai":
        return OpenAILLMClient()
    return StubLLMClient()
