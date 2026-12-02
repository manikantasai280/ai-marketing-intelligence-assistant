"""Breadth-first website crawler.

Why BFS: with a page limit and a depth limit we want the pages closest to the homepage
(navigation, main product pages) first. BFS visits level by level, so when the 30-page budget
runs out we have covered the most important, shallowest pages. DFS would dive into one deep
branch (e.g. blog archives) and waste the budget.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

import httpx
from bs4 import BeautifulSoup

from app.core.config import Settings
from app.crawler.fetcher import fetch
from app.crawler.robots import RobotsPolicy, load_robots
from app.crawler.url_utils import extract_internal_links, hostname_of, looks_like_html_page, normalize_url


@dataclass
class PageRecord:
    requested_url: str
    depth: int
    url: str  # final normalized URL after redirects
    status_code: int | None = None
    # ok | http_error | timeout | network | blocked | too_large | too_many_redirects
    # | non_html | off_site_redirect | duplicate_redirect
    outcome: str = "ok"
    error: str | None = None
    soup: BeautifulSoup | None = None
    internal_links: list[str] = field(default_factory=list)


@dataclass
class SkippedURL:
    url: str
    depth: int
    reason: str  # blocked_by_robots_txt | page_limit | depth_limit


@dataclass
class CrawlResult:
    start_url: str
    host: str
    robots: RobotsPolicy
    pages: list[PageRecord] = field(default_factory=list)
    skipped: list[SkippedURL] = field(default_factory=list)
    link_sources: dict[str, list[str]] = field(default_factory=dict)  # target -> pages linking to it
    notes: list[str] = field(default_factory=list)
    page_limit_reached: bool = False
    depth_limit_reached: bool = False
    duration_seconds: float = 0.0

    @property
    def ok_pages(self) -> list[PageRecord]:
        return [p for p in self.pages if p.outcome == "ok"]


async def _fetch_page(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str, depth: int,
                      host: str, settings: Settings) -> PageRecord:
    async with sem:
        result = await fetch(client, url, settings)
    record = PageRecord(requested_url=url, depth=depth, url=url, status_code=result.status_code)
    if result.error_kind:
        record.outcome, record.error = result.error_kind, result.error
        return record
    final = normalize_url(result.final_url) or result.final_url
    record.url = final
    if (result.status_code or 0) >= 400:
        record.outcome, record.error = "http_error", f"HTTP {result.status_code}"
    elif hostname_of(final) != host:
        record.outcome, record.error = "off_site_redirect", f"Redirected to another host: {final}"
    elif not result.is_html or result.text is None:
        record.outcome = "non_html"
    else:
        record.soup = BeautifulSoup(result.text, "html.parser")
        record.internal_links = extract_internal_links(record.soup, final, host)
    return record


async def crawl_site(start_url: str, client: httpx.AsyncClient, settings: Settings) -> CrawlResult:
    started = time.monotonic()
    start = normalize_url(start_url) or start_url
    notes: list[str] = []

    # If the start URL redirects to another host (example.com -> www.example.com) we audit the
    # host it lands on. Probe first so robots.txt is loaded from the correct origin.
    probe = await fetch(client, start, settings, want_body=False)
    if not probe.error_kind:
        landed = normalize_url(probe.final_url)
        if landed and hostname_of(landed) != hostname_of(start):
            notes.append(f"Start URL redirected to {landed}; that hostname was audited.")
            start = landed
    host = hostname_of(start)

    robots = await load_robots(client, start, settings)
    result = CrawlResult(start_url=start, host=host, robots=robots, notes=notes)
    sem = asyncio.Semaphore(settings.concurrency)

    seen: set[str] = {start}       # every URL ever queued (prevents duplicate crawling)
    analyzed: set[str] = set()     # final URLs already analyzed (handles redirect duplicates)
    level, depth, attempted = [start], 0, 0

    while level:
        batch: list[str] = []
        for url in level:
            if not robots.allowed(url):
                result.skipped.append(SkippedURL(url, depth, "blocked_by_robots_txt"))
            elif attempted + len(batch) >= settings.max_pages:
                result.skipped.append(SkippedURL(url, depth, "page_limit"))
                result.page_limit_reached = True
            else:
                batch.append(url)
        attempted += len(batch)

        records = await asyncio.gather(*(_fetch_page(client, sem, u, depth, host, settings) for u in batch))

        next_level: list[str] = []
        for record in records:
            result.pages.append(record)
            if record.outcome != "ok":
                continue
            if record.url in analyzed:  # e.g. /a redirected to /b that we already have
                record.outcome, record.soup, record.internal_links = "duplicate_redirect", None, []
                continue
            analyzed.add(record.url)
            seen.add(record.url)
            for link in record.internal_links:
                result.link_sources.setdefault(link, []).append(record.url)
                if link in seen or not looks_like_html_page(link):
                    continue
                seen.add(link)
                if depth >= settings.max_depth:
                    result.skipped.append(SkippedURL(link, depth + 1, "depth_limit"))
                    result.depth_limit_reached = True
                else:
                    next_level.append(link)
        # Faceted URLs (?filter=...) can explode into hundreds of near-duplicates. Within a level,
        # visit plain paths first so the page budget goes to distinct pages. (sort is stable)
        next_level.sort(key=lambda u: "?" in u)
        level, depth = next_level, depth + 1

    result.duration_seconds = round(time.monotonic() - started, 2)
    return result
