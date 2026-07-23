"""Step 2 of image generation: render the mockup image via kie.ai (Nano Banana 2).

kie.ai's job API (https://docs.kie.ai): POST createTask returns a taskId; poll recordInfo
until the state is success/fail; the finished image URLs live in `resultJson.resultUrls`.
We download the first result and return its bytes.

Provider-adapter convention: base class, stub no-op default, real client behind the key.
With no KIE_API_KEY the stub returns None and no image is produced.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

POLL_INTERVAL = 5  # seconds between status checks
_TERMINAL_OK = {"success"}
_TERMINAL_FAIL = {"fail", "failed", "error"}

# The image model's safety filter blocks the render when the reference screenshot makes it
# reproduce a real person's likeness (beauty/salon/portrait sites). Detected in the fail
# message, we retry once WITHOUT the reference image (text-only rarely trips the filter).
_CONTENT_BLOCK_MARKERS = ("policy", "prohibited", "filtered", "no images found", "violat")


def _is_content_block(error: str) -> bool:
    e = (error or "").lower()
    return any(m in e for m in _CONTENT_BLOCK_MARKERS)


@dataclass
class ImageResult:
    """Outcome of a render: image bytes on success, a human-readable reason on failure."""

    data: bytes | None = None
    error: str = ""


class ImageClient:
    def render(self, prompt: str, image_urls: list[str]) -> ImageResult:
        return ImageResult()


class StubImageClient(ImageClient):
    """No-op default: with no key configured, no image is rendered."""

    def render(self, prompt: str, image_urls: list[str]) -> ImageResult:
        return ImageResult(error="No image provider configured (KIE_API_KEY unset)")


class KieImageClient(ImageClient):
    """Create a Nano Banana job, poll it to completion, download the result image."""

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {settings.KIE_API_KEY}",
            "Content-Type": "application/json",
        }

    def _create_task(self, prompt: str, image_urls: list[str]) -> tuple[str | None, str]:
        payload = {
            "model": settings.KIE_IMAGE_MODEL,
            "input": {
                "prompt": prompt,
                "image_input": image_urls,
                "aspect_ratio": settings.KIE_IMAGE_ASPECT,
                "resolution": settings.KIE_IMAGE_RESOLUTION,
                "output_format": "png",
            },
        }
        resp = requests.post(
            f"{settings.KIE_BASE_URL.rstrip('/')}/api/v1/jobs/createTask",
            headers=self._headers(),
            json=payload,
            timeout=60,
        )
        if resp.status_code != 200:
            logger.warning("kie createTask HTTP %s: %s", resp.status_code, resp.text[:200])
            return None, f"kie createTask HTTP {resp.status_code}"
        task_id = (resp.json().get("data") or {}).get("taskId")
        if not task_id:
            logger.warning("kie createTask returned no taskId: %s", resp.text[:200])
            return None, "kie createTask returned no task id"
        return task_id, ""

    def _poll(self, task_id: str) -> tuple[str | None, str]:
        """Poll recordInfo until success/fail; return (image URL, error message)."""
        deadline = time.monotonic() + settings.KIE_POLL_TIMEOUT
        while time.monotonic() < deadline:
            resp = requests.get(
                f"{settings.KIE_BASE_URL.rstrip('/')}/api/v1/jobs/recordInfo",
                headers=self._headers(),
                params={"taskId": task_id},
                timeout=30,
            )
            if resp.status_code != 200:
                logger.warning("kie recordInfo HTTP %s: %s", resp.status_code, resp.text[:200])
                return None, f"kie recordInfo HTTP {resp.status_code}"
            data = resp.json().get("data") or {}
            state = str(data.get("state", "")).lower()
            if state in _TERMINAL_OK:
                url = _first_result_url(data.get("resultJson"))
                return url, "" if url else "kie reported success but returned no image URL"
            if state in _TERMINAL_FAIL:
                msg = data.get("failMsg") or "image generation failed"
                logger.warning("kie job %s failed: %s", task_id, msg)
                return None, str(msg)
            time.sleep(POLL_INTERVAL)
        logger.warning("kie job %s timed out after %ss", task_id, settings.KIE_POLL_TIMEOUT)
        return None, f"timed out after {settings.KIE_POLL_TIMEOUT}s"

    def render(self, prompt: str, image_urls: list[str]) -> ImageResult:
        if not settings.KIE_API_KEY:
            logger.warning("KIE_API_KEY not set; skipping image render")
            return ImageResult(error="KIE_API_KEY not set")
        result = self._render_once(prompt, image_urls)
        # A content-policy block with a reference image is almost always the model refusing
        # to reproduce a real person from the screenshot — retry text-only.
        if not result.data and image_urls and _is_content_block(result.error):
            logger.info("Content filter blocked the render; retrying without the reference image")
            retry = self._render_once(prompt, [])
            if retry.data:
                return retry
            retry.error = f"{result.error} (retry without reference also failed: {retry.error})"
            return retry
        return result

    def _render_once(self, prompt: str, image_urls: list[str]) -> ImageResult:
        try:
            task_id, err = self._create_task(prompt, image_urls)
            if not task_id:
                return ImageResult(error=err)
            url, err = self._poll(task_id)
            if not url:
                return ImageResult(error=err)
            img = requests.get(url, timeout=120)
            if img.status_code != 200:
                logger.warning("kie result download HTTP %s", img.status_code)
                return ImageResult(error=f"result download HTTP {img.status_code}")
            return ImageResult(data=img.content)
        except Exception:
            logger.exception("kie image render failed")
            return ImageResult(error="image render raised an exception")


def _first_result_url(result_json) -> str | None:
    """`resultJson` is a JSON string carrying `resultUrls` (may already be parsed)."""
    if not result_json:
        return None
    try:
        obj = json.loads(result_json) if isinstance(result_json, str) else result_json
    except (json.JSONDecodeError, TypeError):
        logger.warning("kie resultJson not parseable: %s", str(result_json)[:200])
        return None
    urls = obj.get("resultUrls") or []
    return urls[0] if urls else None


def get_image_client() -> ImageClient:
    return KieImageClient() if settings.KIE_API_KEY else StubImageClient()
