"""Persist what the `ai_brand` tier needs about a lead's existing site.

Wraps `capture.py` (screenshots + tiles + text) and `assets.py` (real logo and photo
files) and writes them to `SiteContent` / `ExtractedAsset`. One row per lead, replaced on
re-extraction — old files are deleted so the media directory does not grow without bound.

Every failure is survivable: no website, unreachable site, failed capture and failed
downloads each just narrow what the brief has to work with.
"""

from __future__ import annotations

import logging
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from django.core.files.base import ContentFile
from django.db import transaction

from apps.generation.assets import collect_assets
from apps.generation.capture import capture_page, homepage_url
from apps.generation.models import ExtractedAsset, SiteContent
from scraper.maps import normalize_website_url

logger = logging.getLogger(__name__)


def _clear_previous(content: SiteContent) -> None:
    """Delete the files of a previous run so re-extraction does not leak media."""
    for asset in content.assets.all():
        asset.file.delete(save=False)
        asset.thumbnail.delete(save=False)
        asset.delete()
    if content.screenshot:
        content.screenshot.delete(save=False)
    content.tiles = []


def extract_site_content(lead) -> SiteContent:
    """Capture the lead's homepage and download its assets. Always returns a row."""
    content, _ = SiteContent.objects.get_or_create(lead=lead)
    with transaction.atomic():
        _clear_previous(content)

    normalized = normalize_website_url(lead.website) if lead.website else ""
    if not normalized:
        content.source_url = ""
        content.ok = False
        content.error = "Lead has no website"
        content.save()
        return content

    target = homepage_url(normalized)
    content.source_url = target

    capture = capture_page(target)
    if capture is None:
        content.ok = False
        content.error = "Page capture failed"
        content.save()
        return content

    content.text_dump = capture.text[:20000]
    content.page_height = capture.height
    content.truncated = capture.truncated
    content.ok = True
    content.error = ""
    content.save()

    content.screenshot.save(f"lead-{lead.id}-page.png", ContentFile(capture.full_png), save=False)
    tile_paths = []
    for index, tile in enumerate(capture.tiles):
        name = f"content/tiles/lead-{lead.id}-{index:02d}.png"
        path = content.screenshot.storage.save(name, ContentFile(tile))
        tile_paths.append(path)
    content.tiles = tile_paths
    content.save()

    try:
        candidates = collect_assets(target, capture.html)
    except Exception:
        logger.exception("Asset collection failed for %s", target)
        candidates = []

    for index, candidate in enumerate(candidates):
        asset = ExtractedAsset(
            content=content,
            source_url=candidate.source_url,
            kind=candidate.kind,
            width=candidate.width,
            height=candidate.height,
            area=candidate.area,
            bytes=len(candidate.content),
        )
        suffix = PurePosixPath(urlsplit(candidate.source_url).path).suffix.lower()
        if suffix not in (".png", ".jpg", ".jpeg", ".webp"):
            suffix = ".jpg"
        asset.file.save(
            f"lead-{lead.id}-{candidate.kind}-{index:02d}{suffix}",
            ContentFile(candidate.content),
            save=False,
        )
        if candidate.thumbnail:
            asset.thumbnail.save(
                f"lead-{lead.id}-thumb-{index:02d}.jpg",
                ContentFile(candidate.thumbnail),
                save=False,
            )
        asset.save()

    logger.info(
        "Extracted %s: %s tiles, %s assets", target, len(tile_paths), content.assets.count()
    )
    return content
