import logging
import os
import platform
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from urllib.parse import quote_plus, urlparse

import pandas as pd
from playwright.sync_api import Page, sync_playwright

from scraper.web_loader import SimpleWebLoader

DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36"
)
RESULT_LINK_XPATH = '//a[contains(@href, "https://www.google.com/maps/place")]'
RESULT_FEED_XPATH = '//div[@role="feed"]'
SEARCH_INPUT_SELECTORS = [
    '//form[contains(@jsaction,"searchboxFormSubmit")]//input[@name="q"]',
    '//input[@id="searchboxinput"]',
    '//input[@name="q"]',
    '//input[@aria-label="Search Google Maps"]',
]
PLACE_NAME_SELECTORS = [
    '//h1[contains(@class, "DUwDvf")]',
    '//h1[contains(@class, "fontHeadlineLarge")]',
    '//div[@role="main"]//h1',
]
EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b")
PRIORITY_LINK_KEYWORDS = (
    "contact",
    "contacts",
    "kontakt",
    "impressum",
    "about",
    "team",
    "staff",
    "legal",
)


@dataclass
class Place:
    name: str = ""
    address: str = ""
    website: str = ""
    email: str = ""
    phone_number: str = ""
    reviews_count: int | None = None
    reviews_average: float | None = None
    store_shopping: str = "No"
    in_store_pickup: str = "No"
    store_delivery: str = "No"
    place_type: str = ""
    opens_at: str = ""
    introduction: str = ""


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )


def extract_text(page: Page, xpath: str) -> str:
    try:
        if page.locator(xpath).count() > 0:
            return page.locator(xpath).inner_text()
    except Exception as e:
        logging.warning(f"Failed to extract text for xpath {xpath}: {e}")
    return ""


def extract_first_available_text(page: Page, xpaths: list[str]) -> str:
    for xpath in xpaths:
        value = extract_text(page, xpath)
        if value:
            return value
    return ""


def wait_for_any_selector(page: Page, selectors: list[str], timeout_ms: int = 15000) -> bool:
    deadline = time.time() + (timeout_ms / 1000)
    while time.time() < deadline:
        for selector in selectors:
            try:
                if page.locator(selector).first.is_visible(timeout=1000):
                    return True
            except Exception:
                continue
        page.wait_for_timeout(500)
    return False


def _try_accept_google_consent(page: Page) -> None:
    consent_selectors = [
        'button:has-text("Accept all")',
        'button:has-text("I agree")',
        'button:has-text("Accept")',
        'button[aria-label="Accept all"]',
    ]
    for selector in consent_selectors:
        try:
            button = page.locator(selector).first
            if button.count() > 0:
                button.click(timeout=2000)
                page.wait_for_timeout(1000)
                return
        except Exception:
            continue


def _open_search_results(page: Page, search_for: str) -> None:
    encoded_query = quote_plus(search_for)
    page.goto(
        f"https://www.google.com/maps/search/{encoded_query}?hl=en&gl=us", timeout=60000
    )
    _try_accept_google_consent(page)

    if wait_for_any_selector(page, [RESULT_FEED_XPATH, *SEARCH_INPUT_SELECTORS], timeout_ms=20000):
        return

    page.goto("https://www.google.com/maps?hl=en&gl=us", timeout=60000)
    _try_accept_google_consent(page)
    if not wait_for_any_selector(page, SEARCH_INPUT_SELECTORS, timeout_ms=20000):
        raise TimeoutError("Google Maps search input did not appear")

    search_box = None
    for selector in SEARCH_INPUT_SELECTORS:
        candidate = page.locator(selector).first
        try:
            if candidate.count() > 0:
                search_box = candidate
                break
        except Exception:
            continue

    if search_box is None:
        raise TimeoutError("Google Maps search input was not found")

    search_box.fill(search_for)
    page.keyboard.press("Enter")


def normalize_website_url(raw_website: str) -> str:
    website = raw_website.strip()
    if not website:
        return ""

    if website.startswith(("http://", "https://")):
        normalized = website
    else:
        normalized = f"https://{website}"

    parsed = urlparse(normalized)
    if not parsed.netloc:
        return ""

    return normalized


def extract_emails_from_website(website: str, email_cache: dict[str, str]) -> str:
    normalized_website = normalize_website_url(website)
    if not normalized_website:
        return ""

    if normalized_website in email_cache:
        return email_cache[normalized_website]

    try:
        loader = SimpleWebLoader(
            normalized_website,
            continue_on_failure=True,
            timeout=10,
            bs_get_text_kwargs={"separator": " ", "strip": True},
        )
        root_doc, links, root_mailto_emails = loader.load_url_with_links(
            normalized_website, max_links=20
        )
        pages_to_scan = [normalized_website]

        prioritized_links = sorted(
            links,
            key=lambda link: (
                0 if any(keyword in link.lower() for keyword in PRIORITY_LINK_KEYWORDS) else 1,
                link,
            ),
        )
        pages_to_scan.extend(prioritized_links[:8])

        unique_emails: list[str] = []
        seen_emails = set()
        seen_pages = set()

        for email in root_mailto_emails:
            if email not in seen_emails:
                seen_emails.add(email)
                unique_emails.append(email)

        for index, page_url in enumerate(pages_to_scan):
            if page_url in seen_pages:
                continue
            seen_pages.add(page_url)

            if index == 0:
                page_content = root_doc.page_content
            else:
                try:
                    child_doc, _, child_mailto_emails = loader.load_url_with_links(
                        page_url, max_links=0
                    )
                    page_content = child_doc.page_content
                    for email in child_mailto_emails:
                        if email not in seen_emails:
                            seen_emails.add(email)
                            unique_emails.append(email)
                except Exception as e:
                    logging.warning(f"Failed to load child page {page_url}: {e}")
                    continue

            for email in EMAIL_RE.findall(page_content):
                if email not in seen_emails:
                    seen_emails.add(email)
                    unique_emails.append(email)

        email_value = ", ".join(unique_emails)
        email_cache[normalized_website] = email_value
        return email_value
    except Exception as e:
        logging.warning(f"Failed to extract email from website {normalized_website}: {e}")
        email_cache[normalized_website] = ""
        return ""


def click_listing_by_url(page: Page, listing_url: str, max_scroll_attempts: int = 12) -> bool:
    feed = page.locator(RESULT_FEED_XPATH).first
    listing_xpath = f'//a[@href="{listing_url}"]'

    for _ in range(max_scroll_attempts):
        listing = page.locator(listing_xpath).first
        try:
            if listing.count() > 0:
                listing.scroll_into_view_if_needed(timeout=3000)
                page.wait_for_timeout(300)
                listing.click(timeout=5000)
                return True
        except Exception:
            pass

        feed.evaluate("(element) => element.scrollBy(0, element.clientHeight * 0.85)")
        page.wait_for_timeout(800)

    return False


def extract_place(page: Page) -> Place:
    # XPaths
    name_xpath = '//h1[contains(@class, "DUwDvf")]'
    address_xpath = '//button[@data-item-id="address"]//div[contains(@class, "fontBodyMedium")]'
    website_xpath = '//a[@data-item-id="authority"]//div[contains(@class, "fontBodyMedium")]'
    phone_number_xpath = (
        '//button[contains(@data-item-id, "phone:tel:")]//div[contains(@class, "fontBodyMedium")]'
    )
    reviews_count_xpath = '//div[contains(@class, "fontBodyMedium") and contains(@class, "dmRWX")]//span//span//span[@aria-label]'
    reviews_average_xpath = '//div[contains(@class, "fontBodyMedium") and contains(@class, "dmRWX")]//span[@aria-hidden]'
    info1 = '//div[@class="LTs0Rc"][1]'
    info2 = '//div[@class="LTs0Rc"][2]'
    info3 = '//div[@class="LTs0Rc"][3]'
    opens_at_xpath = (
        '//button[contains(@data-item-id, "oh")]//div[contains(@class, "fontBodyMedium")]'
    )
    opens_at_xpath2 = '//div[@class="MkV9"]//span[@class="ZDu9vd"]//span[2]'
    place_type_xpath = '//div[@class="LBgpqf"]//button[@class="DkEaL "]'
    intro_xpath = '//div[@class="WeS02d fontBodyMedium"]//div[@class="PYvSYb "]'

    place = Place()
    place.name = extract_first_available_text(page, PLACE_NAME_SELECTORS) or extract_text(
        page, name_xpath
    )
    place.address = extract_text(page, address_xpath)
    place.website = extract_text(page, website_xpath)
    place.phone_number = extract_text(page, phone_number_xpath)
    place.place_type = extract_text(page, place_type_xpath)
    place.introduction = extract_text(page, intro_xpath) or "None Found"

    # Reviews Count
    reviews_count_raw = extract_text(page, reviews_count_xpath)
    if reviews_count_raw:
        try:
            temp = (
                reviews_count_raw.replace("\xa0", "")
                .replace("(", "")
                .replace(")", "")
                .replace(",", "")
            )
            place.reviews_count = int(temp)
        except Exception as e:
            logging.warning(f"Failed to parse reviews count: {e}")
    # Reviews Average
    reviews_avg_raw = extract_text(page, reviews_average_xpath)
    if reviews_avg_raw:
        try:
            temp = reviews_avg_raw.replace(" ", "").replace(",", ".")
            place.reviews_average = float(temp)
        except Exception as e:
            logging.warning(f"Failed to parse reviews average: {e}")
    # Store Info
    for info_xpath in (info1, info2, info3):
        info_raw = extract_text(page, info_xpath)
        if info_raw:
            temp = info_raw.split("·")
            if len(temp) > 1:
                check = temp[1].replace("\n", "").lower()
                if "shop" in check:
                    place.store_shopping = "Yes"
                if "pickup" in check:
                    place.in_store_pickup = "Yes"
                if "delivery" in check:
                    place.store_delivery = "Yes"
    # Opens At
    opens_at_raw = extract_text(page, opens_at_xpath)
    if opens_at_raw:
        opens = opens_at_raw.split("⋅")
        if len(opens) > 1:
            place.opens_at = opens[1].replace("\u202f", "")
        else:
            place.opens_at = opens_at_raw.replace("\u202f", "")
    else:
        opens_at2_raw = extract_text(page, opens_at_xpath2)
        if opens_at2_raw:
            opens = opens_at2_raw.split("⋅")
            if len(opens) > 1:
                place.opens_at = opens[1].replace("\u202f", "")
            else:
                place.opens_at = opens_at2_raw.replace("\u202f", "")
    return place


def collect_listing_urls(page: Page, total: int) -> list[str]:
    page.wait_for_selector(RESULT_LINK_XPATH, timeout=15000)
    feed = page.locator(RESULT_FEED_XPATH).first
    page.wait_for_timeout(1500)

    collected_urls = []
    seen_urls = set()
    stagnant_rounds = 0

    while len(collected_urls) < total and stagnant_rounds < 8:
        current_urls = page.locator(RESULT_LINK_XPATH).evaluate_all(
            """
            elements => elements
                .map(element => element.href)
                .filter(Boolean)
            """
        )

        previous_count = len(collected_urls)
        for url in current_urls:
            if url not in seen_urls:
                seen_urls.add(url)
                collected_urls.append(url)

        logging.info(f"Currently Found: {len(collected_urls)}")
        if len(collected_urls) >= total:
            break

        if len(collected_urls) == previous_count:
            stagnant_rounds += 1
        else:
            stagnant_rounds = 0

        feed.evaluate("(element) => element.scrollBy(0, element.clientHeight * 0.9)")
        page.wait_for_timeout(1200)

    if stagnant_rounds >= 8:
        logging.info("Arrived at all available")

    return collected_urls[:total]


def _env_headless() -> bool:
    """Choose a safe default for local GUI vs. container/server execution."""
    raw = os.environ.get("SCRAPER_HEADLESS")
    if raw is not None:
        return raw.strip().lower() in ("1", "true", "yes")

    if os.environ.get("DISPLAY"):
        return False

    return os.path.exists("/.dockerenv") or platform.system() != "Windows"


def scrape_places(
    search_for: str,
    total: int,
    on_place: Callable[[Place, int, int], None] | None = None,
) -> list[Place]:
    """Scrape Google Maps listings.

    on_place(place, index, total) is invoked after each successful extraction so callers
    (e.g. a Celery task) can stream leads into the DB instead of waiting for the full CSV.
    """
    setup_logging()
    places: list[Place] = []
    email_cache: dict[str, str] = {}
    headless = _env_headless()
    browser_path = os.environ.get("SCRAPER_BROWSER_PATH", "").strip()
    with sync_playwright() as p:
        if browser_path:
            browser = p.chromium.launch(executable_path=browser_path, headless=headless)
        elif platform.system() == "Windows":
            win_path = r"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
            browser = p.chromium.launch(executable_path=win_path, headless=headless)
        else:
            browser = p.chromium.launch(headless=headless)
        context = browser.new_context(user_agent=DESKTOP_USER_AGENT, locale="en-US")
        # Bypass Google's cookie-consent interstitial. Headless Chromium is served the
        # consent wall (localized, e.g. Polish) and never persists a consent cookie, so
        # the search form never renders. Seeding SOCS skips the wall.
        context.add_cookies(
            [{"name": "SOCS", "value": "CAESHAgBEhIaAB", "domain": ".google.com", "path": "/"}]
        )
        page = context.new_page()
        try:
            _open_search_results(page, search_for)
            listing_urls = collect_listing_urls(page, total)
            logging.info(f"Total Found: {len(listing_urls)}")
            page.locator(RESULT_FEED_XPATH).first.evaluate("(element) => element.scrollTo(0, 0)")
            page.wait_for_timeout(1000)
            for idx, listing_url in enumerate(listing_urls):
                try:
                    if not click_listing_by_url(page, listing_url):
                        raise TimeoutError("Listing did not become clickable in the results feed")
                    if not wait_for_any_selector(page, PLACE_NAME_SELECTORS, timeout_ms=15000):
                        raise TimeoutError("Place title did not appear")
                    time.sleep(1.5)  # Give time for details to load
                    place = extract_place(page)
                    if place.name:
                        if place.website:
                            place.email = extract_emails_from_website(place.website, email_cache)
                        places.append(place)
                        if on_place is not None:
                            try:
                                on_place(place, idx + 1, len(listing_urls))
                            except Exception as e:
                                logging.warning(f"on_place callback failed for {place.name}: {e}")
                        logging.info(f"Parsed {idx + 1}/{len(listing_urls)}: {place.name}")
                    else:
                        logging.warning(f"No name found for listing {idx + 1}, skipping.")
                except Exception as e:
                    logging.warning(f"Failed to extract listing {idx + 1}: {e}")
        finally:
            browser.close()
    return places


def save_places_to_csv(places: list[Place], output_path: str = "result.csv", append: bool = False):
    df = pd.DataFrame([asdict(place) for place in places])
    if not df.empty:
        preserved_columns = {"name", "address", "website", "email", "phone_number"}
        for column in df.columns:
            if column not in preserved_columns and df[column].nunique() == 1:
                df.drop(column, axis=1, inplace=True)
        file_exists = os.path.isfile(output_path)
        mode = "a" if append else "w"
        header = not (append and file_exists)
        df.to_csv(output_path, index=False, mode=mode, header=header)
        logging.info(f"Saved {len(df)} places to {output_path} (append={append})")
    else:
        logging.warning("No data to save. DataFrame is empty.")
