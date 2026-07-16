"""AI generation adapters for the paid tiers (plan stage 3, tiers 2-3 / milestone M6).

Stub clients are the default and return None, so generate_mockup transparently falls back to
the tier-1 template renderer / Playwright screenshot. Real clients (Anthropic for HTML, an
image model for mockups) activate only when their API key is configured.
"""
from __future__ import annotations

import logging
from typing import Optional

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class LLMClient:
    def generate_site_html(self, context: dict) -> Optional[str]:
        return None


class StubLLMClient(LLMClient):
    """No-op: signals the caller to fall back to the template renderer."""


class AnthropicLLMClient(LLMClient):
    def generate_site_html(self, context: dict) -> Optional[str]:
        key = settings.ANTHROPIC_API_KEY
        if not key:
            logger.warning("ANTHROPIC_API_KEY not set; falling back to template")
            return None
        prompt = (
            "Build a single, self-contained, responsive HTML page (inline CSS, no external JS) "
            "for this local business. Modern-minimalist style, light/dark aware, accessible, one "
            "clear call-to-action. Return ONLY the HTML.\n\n"
            f"Business: {context.get('name')}\nCategory: {context.get('category_label')}\n"
            f"Phone: {context.get('phone')}\nAddress: {context.get('address')}\n"
            f"Tagline: {context.get('tagline')}"
        )
        try:
            resp = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": settings.GENERATION_LLM_MODEL,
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


class ImageClient:
    def generate_mockup_image(self, context: dict) -> Optional[bytes]:
        return None


class StubImageClient(ImageClient):
    """No-op: signals the caller to fall back to a Playwright screenshot."""


def get_llm_client() -> LLMClient:
    if getattr(settings, "GENERATION_LLM_PROVIDER", "stub").lower() == "anthropic":
        return AnthropicLLMClient()
    return StubLLMClient()


def get_image_client() -> ImageClient:
    # Only a stub ships today; real image providers plug in here.
    return StubImageClient()
