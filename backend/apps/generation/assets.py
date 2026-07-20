"""Download the lead's real logo and photos so the mockup can use their brand.

The model understands the old site from screenshots (`capture.py`), but a screenshot is
pixels — you cannot put a cropped, text-covered logo into a new design. So the files
themselves are fetched by URL from the post-JS HTML the capture already produced.

Pure-ish: `find_logo_url` and `find_photo_urls` take HTML and return URLs, so they test
against fixtures with no network.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MIN_PHOTO_SIDE = 200
MAX_ASSET_BYTES = 5 * 1024 * 1024
MIN_ICON_SIDE = 64
THUMBNAIL_SIDE = 256
SKIP_EXTENSIONS = (".svg", ".gif", ".ico")
LOGO_HINT = re.compile(r"logo|brand|wordmark", re.IGNORECASE)
# Sprite sheets, tracking pixels and placeholder art that no design should inherit.
JUNK_HINT = re.compile(r"sprite|pixel|spacer|placeholder|1x1|blank|loading", re.IGNORECASE)


@dataclass
class AssetCandidate:
    source_url: str
    content: bytes
    kind: str  # "logo" | "photo"
    width: int = 0
    height: int = 0
    thumbnail: bytes | None = None

    @property
    def area(self) -> int:
        return self.width * self.height


def _abs(base: str, src: str) -> str:
    return urljoin(base, (src or "").strip())


def _skip(url: str) -> bool:
    path = urlsplit(url).path.lower()
    return path.endswith(SKIP_EXTENSIONS) or bool(JUNK_HINT.search(url))


def find_logo_url(html: str, base_url: str) -> str:
    """First match wins: og:image, then a big favicon, then a logo-ish img, then header img."""
    soup = BeautifulSoup(html, "html.parser")

    og = soup.find("meta", attrs={"property": re.compile("^og:image$", re.I)})
    if og and og.get("content"):
        return _abs(base_url, og["content"])

    for link in soup.find_all("link", attrs={"rel": True, "href": True}):
        rel = " ".join(link.get("rel")).lower()
        if "icon" not in rel:
            continue
        sizes = link.get("sizes", "")
        largest = 0
        for token in re.findall(r"(\d+)x(\d+)", sizes):
            largest = max(largest, int(token[0]))
        if largest >= MIN_ICON_SIDE:
            return _abs(base_url, link["href"])

    for img in soup.find_all("img", src=True):
        haystack = " ".join(
            [img.get("src", ""), img.get("alt", ""), " ".join(img.get("class") or [])]
        )
        if LOGO_HINT.search(haystack):
            return _abs(base_url, img["src"])

    header = soup.find("header")
    if header:
        img = header.find("img", src=True)
        if img:
            return _abs(base_url, img["src"])

    return ""


def find_photo_urls(html: str, base_url: str, *, limit: int = 10) -> list[str]:
    """Candidate photo URLs in document order, junk and duplicates removed.

    Order is deliberate: a page puts its best imagery near the top, and the eventual
    `-area` ordering happens after download, when real dimensions are known.
    """
    soup = BeautifulSoup(html, "html.parser")
    seen: set[str] = set()
    urls: list[str] = []

    for img in soup.find_all("img"):
        # Lazy-loaded images keep the real file in data-src / srcset.
        raw = img.get("src") or img.get("data-src") or ""
        if not raw and img.get("srcset"):
            raw = img["srcset"].split(",")[0].strip().split(" ")[0]
        if not raw:
            continue
        url = _abs(base_url, raw)
        if not url.startswith(("http://", "https://")) or url in seen or _skip(url):
            continue
        # Declared dimensions, when present, filter obvious icons before downloading.
        try:
            if int(img.get("width", MIN_PHOTO_SIDE)) < MIN_PHOTO_SIDE:
                continue
            if int(img.get("height", MIN_PHOTO_SIDE)) < MIN_PHOTO_SIDE:
                continue
        except TypeError, ValueError:
            pass
        seen.add(url)
        urls.append(url)
        if len(urls) >= limit * 2:  # over-collect; the size filter drops some after download
            break

    return urls


def _measure(content: bytes) -> tuple[int, int]:
    from PIL import Image

    with Image.open(io.BytesIO(content)) as img:
        return img.size


def make_thumbnail(content: bytes, side: int = THUMBNAIL_SIDE) -> bytes | None:
    """Small preview of an asset — this is what goes to the model, not the full file."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(content)) as img:
            img = img.convert("RGB")
            img.thumbnail((side, side))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=82)
            return buf.getvalue()
    except Exception:
        logger.exception("Thumbnail failed")
        return None


def _download(url: str, timeout: int = 10) -> bytes | None:
    try:
        resp = requests.get(url, timeout=timeout, stream=True)
        if resp.status_code != 200:
            return None
        content = resp.content
        if not content or len(content) > MAX_ASSET_BYTES:
            return None
        return content
    except Exception:
        logger.debug("Asset download failed: %s", url)
        return None


def collect_assets(base_url: str, html: str, *, max_photos: int = 10) -> list[AssetCandidate]:
    """Download the logo and up to `max_photos` usable photos, biggest first.

    Best-effort per asset: one failed download costs that asset, nothing else.
    """
    assets: list[AssetCandidate] = []

    logo_url = find_logo_url(html, base_url)
    if logo_url:
        content = _download(logo_url)
        if content:
            try:
                w, h = _measure(content)
            except Exception:
                w = h = 0
            assets.append(
                AssetCandidate(
                    source_url=logo_url,
                    content=content,
                    kind="logo",
                    width=w,
                    height=h,
                    thumbnail=make_thumbnail(content),
                )
            )

    photos: list[AssetCandidate] = []
    for url in find_photo_urls(html, base_url, limit=max_photos):
        if url == logo_url:
            continue
        content = _download(url)
        if not content:
            continue
        try:
            w, h = _measure(content)
        except Exception:
            continue
        if w < MIN_PHOTO_SIDE or h < MIN_PHOTO_SIDE:
            continue
        photos.append(
            AssetCandidate(
                source_url=url,
                content=content,
                kind="photo",
                width=w,
                height=h,
                thumbnail=make_thumbnail(content),
            )
        )

    photos.sort(key=lambda a: a.area, reverse=True)
    assets.extend(photos[:max_photos])
    return assets
