"""Render a mockup HTML string to a PNG preview via Playwright (reuses the scraper's browser).

Runs headless regardless of SCRAPER_HEADLESS so it works on a server. Best-effort: returns
None on failure so mockup generation still succeeds without a preview image.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def render_html_to_png(html: str, out_path: str, width: int = 1280, height: int = 800) -> bool:
    from playwright.sync_api import sync_playwright

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": width, "height": height})
            try:
                page.set_content(html, wait_until="networkidle", timeout=15000)
            except Exception:
                # networkidle can time out on slow font CDNs; screenshot what we have.
                pass
            page.screenshot(path=out_path, full_page=True)
            browser.close()
        return True
    except Exception:
        logger.exception("Screenshot render failed for %s", out_path)
        return False
