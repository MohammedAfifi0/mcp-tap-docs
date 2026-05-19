"""
Live fetcher for Tap Payments documentation pages.

We exploit ReadMe's SSR payload: every page has a `<script id="ssr-props">`
JSON blob containing a clean, pre-rendered HTML body at
`rdmd.dehydrated.body`. That gives us article content without sidebars,
nav, or scripts, with no need for a JS-rendered browser.

This module is async-friendly, thread-safe, and rate-limits itself with
a small semaphore so we don't hammer Tap when the cache is cold.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Optional

import html2text
import httpx
from bs4 import BeautifulSoup

BASE = "https://developers.tap.company"
USER_AGENT = (
    "Mozilla/5.0 (compatible; tap-docs-mcp/0.1; "
    "+https://github.com/MohammedAfifi0/mcp-tap-docs)"
)
DEFAULT_TIMEOUT = 25.0
MAX_CONCURRENCY = 6  # be polite to Tap


_converter = html2text.HTML2Text()
_converter.ignore_links = False
_converter.ignore_images = True
_converter.body_width = 0


@dataclass
class Page:
    section: str            # "reference" / "docs" / "update/docs"
    slug: str               # "tokens"
    url: str                # full URL
    title: str = ""
    markdown: str = ""      # cleaned markdown body
    excerpt: str = ""       # short summary if available
    fetched: bool = False
    error: Optional[str] = None

    @property
    def rel_path(self) -> str:
        return f"{self.section}/{self.slug}.md"


class TapFetcher:
    """Async fetcher + in-memory cache for Tap doc pages."""

    def __init__(self, *, timeout: float = DEFAULT_TIMEOUT, concurrency: int = MAX_CONCURRENCY):
        self._client: Optional[httpx.AsyncClient] = None
        self._timeout = timeout
        self._sem = asyncio.Semaphore(concurrency)
        self._cache: dict[str, Page] = {}
        self._inflight: dict[str, asyncio.Task[Page]] = {}
        self._lock = asyncio.Lock()

    async def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self._timeout,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
                http2=False,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ----- public API ----------------------------------------------------

    def cached(self, section: str, slug: str) -> Optional[Page]:
        return self._cache.get(f"{section}/{slug}")

    async def get(self, section: str, slug: str) -> Page:
        """Fetch (or return cached) Page for section/slug."""
        key = f"{section}/{slug}"
        page = self._cache.get(key)
        if page is not None and page.fetched:
            return page

        async with self._lock:
            task = self._inflight.get(key)
            if task is None:
                task = asyncio.create_task(self._fetch(section, slug))
                self._inflight[key] = task

        try:
            return await task
        finally:
            async with self._lock:
                self._inflight.pop(key, None)

    async def warm_all(self, slugs: list[tuple[str, str]]) -> None:
        """Pre-fetch every (section, slug). Fire-and-forget background warming."""
        await asyncio.gather(
            *(self.get(section, slug) for section, slug in slugs),
            return_exceptions=True,
        )

    # ----- internals -----------------------------------------------------

    async def _fetch(self, section: str, slug: str) -> Page:
        url = f"{BASE}/{section}/{slug}"
        page = Page(section=section, slug=slug, url=url)
        client = await self._ensure_client()
        async with self._sem:
            try:
                r = await client.get(url)
                r.raise_for_status()
                self._parse_into(page, r.text)
            except Exception as e:  # noqa: BLE001
                page.error = f"{type(e).__name__}: {e}"
        page.fetched = True
        self._cache[f"{section}/{slug}"] = page
        return page

    def _parse_into(self, page: Page, html: str) -> None:
        soup = BeautifulSoup(html, "html.parser")
        ssr = soup.find("script", id="ssr-props")
        if ssr is None or not ssr.string:
            # Fallback: try to extract <article> / markdown-body directly
            page.markdown = self._fallback_extract(soup)
            return
        try:
            data = json.loads(ssr.string)
        except json.JSONDecodeError:
            page.markdown = self._fallback_extract(soup)
            return

        doc = (data.get("document") or {}) if isinstance(data, dict) else {}
        page.title = (doc.get("title") or page.slug.replace("-", " ").title()).strip()
        content = doc.get("content") or {}
        page.excerpt = (content.get("excerpt") or "").strip()

        rdmd = (data.get("rdmd") or {}) if isinstance(data, dict) else {}
        body_html = ((rdmd.get("dehydrated") or {}).get("body") or "").strip()
        if not body_html:
            body_html = content.get("body") or ""
        page.markdown = self._html_to_markdown(body_html).strip()

        if page.excerpt and page.excerpt not in page.markdown:
            page.markdown = f"> {page.excerpt}\n\n{page.markdown}"

    @staticmethod
    def _html_to_markdown(html: str) -> str:
        if not html:
            return ""
        return _converter.handle(html)

    def _fallback_extract(self, soup: BeautifulSoup) -> str:
        for el in soup(["nav", "header", "footer", "script", "style", "noscript", "iframe"]):
            el.decompose()
        for cls in ["sidebar", "hub-sidebar", "header-controls"]:
            for el in soup.find_all(class_=re.compile(cls, re.I)):
                el.decompose()
        target = (
            soup.find(attrs={"data-testid": "RDMD"})
            or soup.find(class_="markdown-body")
            or soup.find("article")
            or soup.find("main")
            or soup.body
        )
        if target is None:
            return ""
        return self._html_to_markdown(str(target)).strip()
