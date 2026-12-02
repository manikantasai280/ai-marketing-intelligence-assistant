"""Check the HTTP status of every internal link found during the crawl."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import httpx

from app.core.config import Settings
from app.crawler.crawler import CrawlResult, PageRecord
from app.crawler.fetcher import FetchResult, fetch


@dataclass
class LinkStatus:
    url: str
    status: str  # healthy | broken | unverified
    http_status: int | None = None
    error: str | None = None
    sources: list[str] = field(default_factory=list)
    # False when WE chose not to check it (robots.txt / check limit). Different from a timeout,
    # which is a real "could not verify" about the site.
    checked: bool = True


def _from_crawl_record(target: str, record: PageRecord, sources: list[str]) -> LinkStatus:
    """We already requested this URL while crawling, so reuse that answer (no extra request)."""
    if record.status_code is not None and record.status_code >= 400:
        return LinkStatus(target, "broken", record.status_code, record.error, sources)
    if record.status_code is not None and record.outcome in {"ok", "non_html", "off_site_redirect", "duplicate_redirect"}:
        return LinkStatus(target, "healthy", record.status_code, None, sources)
    return LinkStatus(target, "unverified", record.status_code, record.error or record.outcome, sources)


def _from_fetch(target: str, result: FetchResult, sources: list[str]) -> LinkStatus:
    if result.error_kind:  # timeout / network failure: we do NOT know -> unverified
        return LinkStatus(target, "unverified", result.status_code, result.error, sources)
    if (result.status_code or 0) >= 400:
        return LinkStatus(target, "broken", result.status_code, f"HTTP {result.status_code}", sources)
    return LinkStatus(target, "healthy", result.status_code, None, sources)


async def check_internal_links(client: httpx.AsyncClient, crawl: CrawlResult, settings: Settings) -> tuple[list[LinkStatus], int]:
    """Return (status for each unique internal link target, number of extra HTTP checks made)."""
    by_requested = {p.requested_url: p for p in crawl.pages}
    by_final = {p.url: p for p in crawl.pages if p.outcome == "ok"}
    sem = asyncio.Semaphore(settings.concurrency)
    statuses: list[LinkStatus] = []
    pending: list[tuple[str, list[str]]] = []

    # plain paths first, so the limited check budget is spent on distinct pages, not ?filter= variants
    for target, sources in sorted(crawl.link_sources.items(), key=lambda kv: "?" in kv[0]):
        record = by_requested.get(target) or by_final.get(target)
        if record:
            statuses.append(_from_crawl_record(target, record, sources))
        elif not crawl.robots.allowed(target):
            statuses.append(LinkStatus(target, "unverified", None, "Not checked: disallowed by robots.txt", sources, checked=False))
        elif len(pending) >= settings.max_link_checks:
            statuses.append(LinkStatus(target, "unverified", None, "Not checked: link-check limit reached", sources, checked=False))
        else:
            pending.append((target, sources))

    async def check(target: str, sources: list[str]) -> LinkStatus:
        async with sem:
            # HEAD is lighter than GET, but some servers mishandle it -> confirm failures with GET.
            result = await fetch(client, target, settings, method="HEAD", want_body=False)
            if result.error_kind == "network" or (result.status_code or 0) >= 400:
                result = await fetch(client, target, settings, method="GET", want_body=False)
        return _from_fetch(target, result, sources)

    statuses.extend(await asyncio.gather(*(check(t, s) for t, s in pending)))
    statuses.sort(key=lambda s: (s.status, s.url))
    return statuses, len(pending)
