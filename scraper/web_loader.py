from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Sequence, Union
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import aiohttp
import requests
from bs4 import BeautifulSoup


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    )
}


@dataclass
class PageDocument:
    page_content: str
    metadata: Dict[str, Any]


class SimpleWebLoader:
    def __init__(
        self,
        web_path: Union[str, Sequence[str]] = "",
        *,
        web_paths: Sequence[str] = (),
        header_template: Optional[Dict[str, str]] = None,
        verify_ssl: bool = True,
        continue_on_failure: bool = False,
        parser: str = "html.parser",
        requests_per_second: int = 2,
        timeout: int = 30,
        requests_kwargs: Optional[Dict[str, Any]] = None,
        bs_get_text_kwargs: Optional[Dict[str, Any]] = None,
        bs_kwargs: Optional[Dict[str, Any]] = None,
    ) -> None:
        if web_path and web_paths:
            raise ValueError("Use either web_path or web_paths, not both.")

        if web_paths:
            self.web_paths = list(web_paths)
        elif isinstance(web_path, str):
            self.web_paths = [web_path]
        elif isinstance(web_path, Sequence):
            self.web_paths = list(web_path)
        else:
            raise TypeError("web_path must be str or Sequence[str].")

        self.parser = parser
        self.requests_per_second = requests_per_second
        self.timeout = timeout
        self.continue_on_failure = continue_on_failure
        self.requests_kwargs = requests_kwargs or {}
        self.bs_get_text_kwargs = bs_get_text_kwargs or {}
        self.bs_kwargs = bs_kwargs or {}

        self.session = requests.Session()
        self.session.headers.update(header_template or DEFAULT_HEADERS)
        self.session.verify = verify_ssl

    @property
    def web_path(self) -> str:
        if len(self.web_paths) != 1:
            raise ValueError("This loader contains multiple paths.")
        return self.web_paths[0]

    def _build_metadata(self, soup: BeautifulSoup, url: str) -> Dict[str, Any]:
        title = soup.title.string.strip() if soup.title and soup.title.string else ""

        description = ""
        description_tag = soup.find("meta", attrs={"name": "description"})
        if description_tag and description_tag.get("content"):
            description = description_tag["content"].strip()

        language = ""
        html_tag = soup.find("html")
        if html_tag and html_tag.get("lang"):
            language = html_tag.get("lang", "").strip()

        return {
            "source": url,
            "title": title,
            "description": description,
            "language": language,
        }

    def _parse_response(self, html: str, url: str) -> PageDocument:
        soup = BeautifulSoup(html, self.parser, **self.bs_kwargs)
        text = soup.get_text(**self.bs_get_text_kwargs)
        metadata = self._build_metadata(soup, url)
        return PageDocument(page_content=text, metadata=metadata)

    def _extract_links(
        self,
        soup: BeautifulSoup,
        base_url: str,
        *,
        same_domain_only: bool = True,
        max_links: int = 25,
    ) -> List[str]:
        base_domain = urlparse(base_url).netloc.lower()
        links: List[str] = []
        seen = set()

        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href", "").strip()
            if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                continue

            absolute_url = urljoin(base_url, href)
            parsed = urlparse(absolute_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                continue
            if same_domain_only and parsed.netloc.lower() != base_domain:
                continue

            normalized_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
            if parsed.query:
                normalized_url = f"{normalized_url}?{parsed.query}"

            if normalized_url not in seen:
                seen.add(normalized_url)
                links.append(normalized_url)

            if len(links) >= max_links:
                break

        return links

    def _extract_mailto_emails(self, soup: BeautifulSoup) -> List[str]:
        emails: List[str] = []
        seen = set()

        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href", "").strip()
            if not href.lower().startswith("mailto:"):
                continue

            parsed = urlparse(href)
            raw_path = unquote(parsed.path or "").strip()
            query_values = parse_qs(parsed.query)
            candidates = [raw_path]
            candidates.extend(unquote(value).strip() for value in query_values.get("to", []))

            for candidate in candidates:
                if candidate and candidate not in seen:
                    seen.add(candidate)
                    emails.append(candidate)

        return emails

    def _fetch(self, url: str) -> str:
        response = self.session.get(url, timeout=self.timeout, **self.requests_kwargs)
        response.raise_for_status()
        response.encoding = response.apparent_encoding
        return response.text

    async def _afetch(
        self,
        session: aiohttp.ClientSession,
        url: str,
        semaphore: asyncio.Semaphore,
    ) -> str:
        async with semaphore:
            async with session.get(url, timeout=self.timeout, **self.requests_kwargs) as response:
                response.raise_for_status()
                return await response.text()

    def fetch_raw(self, url: str) -> str:
        """Return raw HTML for a URL (used by site analysis, which inspects <head>/markup)."""
        return self._fetch(url)

    def load(self) -> List[PageDocument]:
        docs: List[PageDocument] = []
        for url in self.web_paths:
            try:
                html = self._fetch(url)
                docs.append(self._parse_response(html, url))
            except Exception:
                if not self.continue_on_failure:
                    raise
        return docs

    def load_url(self, url: str) -> PageDocument:
        html = self._fetch(url)
        return self._parse_response(html, url)

    def load_url_with_links(
        self,
        url: str,
        *,
        same_domain_only: bool = True,
        max_links: int = 25,
    ) -> tuple[PageDocument, List[str], List[str]]:
        html = self._fetch(url)
        soup = BeautifulSoup(html, self.parser, **self.bs_kwargs)
        text = soup.get_text(**self.bs_get_text_kwargs)
        metadata = self._build_metadata(soup, url)
        links = self._extract_links(
            soup,
            url,
            same_domain_only=same_domain_only,
            max_links=max_links,
        )
        mailto_emails = self._extract_mailto_emails(soup)
        return PageDocument(page_content=text, metadata=metadata), links, mailto_emails

    def lazy_load(self) -> Iterator[PageDocument]:
        for url in self.web_paths:
            try:
                html = self._fetch(url)
                yield self._parse_response(html, url)
            except Exception:
                if not self.continue_on_failure:
                    raise

    async def alazy_load(self) -> AsyncIterator[PageDocument]:
        connector = aiohttp.TCPConnector(ssl=self.session.verify)
        semaphore = asyncio.Semaphore(self.requests_per_second)

        async with aiohttp.ClientSession(headers=self.session.headers, connector=connector) as session:
            for url in self.web_paths:
                try:
                    html = await self._afetch(session, url, semaphore)
                    yield self._parse_response(html, url)
                except Exception:
                    if not self.continue_on_failure:
                        raise

