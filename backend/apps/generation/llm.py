"""Single entry point for every LLM call in the project — all go through LangChain (OpenAI).

The project uses OpenAI only, so there is no provider switch: `invoke_text` builds a
`ChatOpenAI` on `OPENAI_MODEL` and returns the reply text, or None when no `OPENAI_API_KEY`
is set (the safe no-op that keeps the pipeline and tests running offline). Callers build
LangChain messages (`SystemMessage`, `HumanMessage`, including vision content blocks) and
hand them here; tests patch `invoke_text` in the caller's module.
"""

from __future__ import annotations

import logging

from django.conf import settings
from langchain_core.messages import HumanMessage, SystemMessage  # noqa: F401 (re-exported)

logger = logging.getLogger(__name__)


def chat_model(*, max_tokens: int = 1024, json_mode: bool = False, timeout: int = 120):
    """A configured ChatOpenAI, or None when no API key is set."""
    if not settings.OPENAI_API_KEY:
        return None
    from langchain_openai import ChatOpenAI

    model_kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    return ChatOpenAI(
        model=settings.OPENAI_MODEL,
        api_key=settings.OPENAI_API_KEY,
        max_tokens=max_tokens,
        timeout=timeout,
        max_retries=1,
        model_kwargs=model_kwargs,
    )


def invoke_text(messages, *, max_tokens: int = 1024, json_mode: bool = False, timeout: int = 120):
    """Invoke the model and return its reply as plain text, or None on no-key/failure."""
    model = chat_model(max_tokens=max_tokens, json_mode=json_mode, timeout=timeout)
    if model is None:
        logger.warning("OPENAI_API_KEY not set; skipping LLM call")
        return None
    try:
        resp = model.invoke(messages)
    except Exception:
        logger.exception("LLM call failed")
        return None
    content = resp.content
    if isinstance(content, list):  # some models reply with content blocks
        content = "".join(b.get("text", "") for b in content if isinstance(b, dict))
    return (content or "").strip() or None
