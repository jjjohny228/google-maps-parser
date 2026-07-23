"""Upload bytes to Cloudflare R2 (S3-compatible) and return a public URL.

kie.ai fetches the input screenshot by URL, and a `MEDIA_ROOT` path on a dev box is not
reachable from a third party. Uploading to R2 first gives a stable public URL to hand to
kie. Best-effort and opt-in: with the R2 settings empty, `upload_public` returns None and
the caller falls back to a `PLATFORM_BASE_URL` media URL (which only works in a deployment
where MEDIA is actually public).
"""

from __future__ import annotations

import logging

from django.conf import settings

logger = logging.getLogger(__name__)


def r2_configured() -> bool:
    return all(
        getattr(settings, key, "")
        for key in (
            "R2_ACCOUNT_ID",
            "R2_ACCESS_KEY_ID",
            "R2_SECRET_ACCESS_KEY",
            "R2_BUCKET",
            "R2_PUBLIC_BASE_URL",
        )
    )


def _client():
    import boto3

    endpoint = f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=settings.R2_ACCESS_KEY_ID,
        aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def upload_public(data: bytes, key: str, content_type: str = "image/png") -> str | None:
    """Put `data` at `key` in the R2 bucket, return its public URL (None if unconfigured)."""
    if not r2_configured():
        logger.info("R2 not configured; skipping upload of %s", key)
        return None
    try:
        _client().put_object(
            Bucket=settings.R2_BUCKET,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
    except Exception:
        logger.exception("R2 upload failed for %s", key)
        return None
    return f"{settings.R2_PUBLIC_BASE_URL.rstrip('/')}/{key.lstrip('/')}"


def download(url: str) -> bytes | None:
    """Fetch bytes from a URL (e.g. an R2 image) — used to inline the mockup into the email."""
    import requests

    try:
        resp = requests.get(url, timeout=60)
        if resp.status_code != 200:
            logger.warning("Download HTTP %s for %s", resp.status_code, url)
            return None
        return resp.content
    except Exception:
        logger.exception("Download failed for %s", url)
        return None
