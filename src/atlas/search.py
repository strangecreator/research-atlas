"""Search public result pages in a separate, short-lived Chromium context."""

import re
import base64
import asyncio
from typing import Literal
from urllib.parse import urljoin, urlsplit, parse_qs, urlencode

from bs4 import BeautifulSoup
from pydantic import BaseModel

from playwright.async_api import Error, async_playwright

from .schema import key
from .sources import PDFError, pdf_url

Engine = Literal["arxiv", "bing", "duckduckgo"]
SITES = {
    "arxiv": ("https://arxiv.org/search/", "li.arxiv-result", "p.title", "p.list-title a", "p.authors"),
    "bing": ("https://www.bing.com/search", "#b_results li.b_algo", "h2 a", "h2 a", ".b_caption p"),
    "duckduckgo": ("https://html.duckduckgo.com/html/", ".result", ".result__a", ".result__a", ".result__snippet"),
}
CHALLENGE = re.compile(
    r"unusual traffic|are you a robot|verify you are human|prove you are human|complete the following challenge|one last step", re.I
)


class Hit(BaseModel):
    title: str
    url: str
    detail: str
    abstract: str = ""


class SearchResults(BaseModel):
    query: str
    engine: Engine
    link: str
    hits: list[Hit] = []
    notice: str = ""
    blocked: bool = False

    def public(self) -> dict:
        return self.model_dump(exclude={"hits": {"__all__": {"abstract"}}, "blocked": True})


def target(engine: Engine, href: str) -> str:
    link = urljoin(SITES[engine][0], href)
    query = parse_qs(urlsplit(link).query)

    if engine == "duckduckgo" and "uddg" in query:
        link = query["uddg"][0]

    if engine == "bing" and "u" in query and query["u"][0].startswith("a1"):
        link = base64.urlsafe_b64decode(query["u"][0][2:] + "===").decode()

    return pdf_url(link)


def parse_results(html: str, query: str, engine: Engine, link: str) -> SearchResults:
    _, selector, label, address, description = SITES[engine]
    results = SearchResults(query=query, engine=engine, link=link)
    dom = BeautifulSoup(html, "html.parser")
    seen = set()

    for item in dom.select(selector):
        title, anchor, detail = item.select_one(label), item.select_one(address), item.select_one(description)

        if not title or not anchor or not anchor.has_attr("href"):
            continue

        try:
            url = target(engine, anchor["href"])
        except (PDFError, ValueError, UnicodeError):
            continue

        if url in seen:
            continue

        seen.add(url)
        name = title.get_text(strip=False)
        text = " ".join(detail.get_text(" ", strip=True).split()) if detail else ""
        abstract = item.select_one(".abstract-full") if engine == "arxiv" else None
        excerpt = " ".join(abstract.get_text(" ", strip=True).split()) if abstract else ""
        results.hits.append(Hit(title=" ".join(name.split())[:260], url=url, detail=text[:230], abstract=excerpt[:800]))

    terms = set(re.findall(r"\w{3,}", query.lower()))

    def priority(hit):
        overlap = terms & set(re.findall(r"\w{3,}", hit.title.lower()))
        return (key(hit.title) == key(query), key(hit.title).startswith(key(query)), len(overlap))

    results.hits = sorted(results.hits, key=priority, reverse=True)[:8]

    if not results.hits:
        if CHALLENGE.search(dom.get_text(" ", strip=True)) or dom.select_one('#captcha, form[action*="captcha"]'):
            results.blocked = True
            results.notice = "The search engine needs human verification. Open the search, finish the challenge and paste a paper link."
        else:
            results.notice = "No matching PDF links from supported publishers. Try a shorter query, another engine or open the search."

    return results


class BrowserSearch:
    def __init__(self):
        self.slots = asyncio.Semaphore(2)

    async def search(self, query: str, engine: Engine = "arxiv") -> SearchResults:
        query = " ".join(query.split())[:320]
        terms = {"query": query, "searchtype": "all", "order": "", "size": 50} if engine == "arxiv" else {"q": query}
        link = SITES[engine][0] + "?" + urlencode(terms)

        async with self.slots, async_playwright() as playwright:
            try:
                browser = await playwright.chromium.launch(headless=True)
            except Error:
                return SearchResults(
                    query=query,
                    engine=engine,
                    link=link,
                    blocked=True,
                    notice="Run 'uv run playwright install chromium' to search locally.",
                )

            try:
                page = await browser.new_page(java_script_enabled=False)
                await page.goto(link, wait_until="domcontentloaded", timeout=25000)
                html = await page.content()
            except Error:
                return SearchResults(
                    query=query, engine=engine, link=link, notice="Search timed out. Try another engine or open the search."
                )
            finally:
                await browser.close()

        return await asyncio.to_thread(parse_results, html, query, engine, link)
