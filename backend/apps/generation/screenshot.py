"""Render a mockup HTML string to a PNG preview via Playwright (reuses the scraper's browser).

Runs headless regardless of SCRAPER_HEADLESS so it works on a server. Best-effort: returns
None on failure so mockup generation still succeeds without a preview image.
"""

import logging
import tempfile
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)


def _localize_media(html: str) -> str:
    """Rewrite hosted media URLs to file:// paths for the screenshot render.

    The mockup's `http://host/media/...` images would only load if the web server were
    reachable from the worker — which it isn't inside Docker. Pointing them at the media
    files on disk lets the render read assets directly, while the stored HTML keeps its
    http URLs for the public page. A no-op when nothing matches.
    """
    base = settings.PLATFORM_BASE_URL.rstrip("/") + settings.MEDIA_URL
    disk = Path(settings.MEDIA_ROOT).as_uri().rstrip("/") + "/"
    return html.replace(base, disk)


def render_html_to_png(html: str, out_path: str, width: int = 1280, height: int = 800) -> bool:
    from playwright.sync_api import sync_playwright

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    html = _localize_media(html)
    # The page is loaded from a real file:// URL rather than set_content: a set_content
    # page has an about:blank origin, from which Chromium blocks all file:// requests, so
    # the localized media (logo, photos) would never load. A file:// origin can.
    tmp = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
    try:
        tmp.write(html)
        tmp.close()
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": width, "height": height})
            try:
                page.goto(Path(tmp.name).as_uri(), wait_until="networkidle", timeout=15000)
            except Exception:
                # networkidle can time out on slow font CDNs; screenshot what we have.
                pass
            page.screenshot(path=out_path, full_page=True)
            browser.close()
        return True
    except Exception:
        logger.exception("Screenshot render failed for %s", out_path)
        return False
    finally:
        Path(tmp.name).unlink(missing_ok=True)
