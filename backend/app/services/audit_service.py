"""The audit workflow, in plain sequential Python (no agent framework needed):

validate URL -> crawl -> check links -> parse+analyze (5 metrics) -> deterministic score
-> LLM recommendations -> structured response
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Callable

import httpx

from app.ai.base import LLMProvider
from app.ai.evidence import build_evidence
from app.ai.recommendations import generate_recommendations
from app.analyzers.ai_readiness import AI_CRAWLERS, analyze_ai_readiness
from app.analyzers.broken_links import analyze_broken_links, build_link_issues
from app.analyzers.common import ParsedPage
from app.analyzers.headings import analyze_headings
from app.analyzers.structured_data import analyze_structured_data
from app.analyzers.title_meta import analyze_title_meta
from app.core.config import Settings
from app.core.errors import AuditFailedError
from app.core.security import validate_public_url
from app.crawler.crawler import CrawlResult, crawl_site
from app.crawler.link_checker import check_internal_links
from app.models.schemas import AuditResponse, CrawlStats, PageSummary, SkippedPage
from app.scoring.scorer import calculate_overall_score
from app.services.audit_store import AuditStore

STATIC_LIMITATIONS = [
    "Only server-rendered HTML is analyzed. Content added by JavaScript is not visible to this crawler.",
    "Only the starting hostname is crawled; subdomains and external sites are excluded.",
    "robots.txt is parsed with Python's standard parser, which does not support the * and $ wildcard patterns.",
    "Structured data checks are basic JSON-LD detection, not full Schema.org validation.",
    "AI Search Readiness is a heuristic of observable signals; it does not predict ChatGPT, Perplexity or Google AI Overview citations.",
]


def _limitations(crawl: CrawlResult, unverified: int) -> list[str]:
    items = list(STATIC_LIMITATIONS) + crawl.notes
    if crawl.page_limit_reached:
        items.append(f"Page limit reached: only the first pages (breadth-first) were crawled; other pages were skipped.")
    if crawl.depth_limit_reached:
        items.append("Depth limit reached: some pages linked from the deepest crawled level were not visited.")
    failed = [p for p in crawl.pages if p.outcome not in {"ok", "duplicate_redirect"}]
    if failed:
        items.append(f"{len(failed)} requested page(s) could not be analyzed (errors, non-HTML or off-site redirects).")
    if unverified:
        items.append(f"{unverified} internal link destination(s) could not be verified; they are neither counted as healthy nor as broken.")
    return items


class AuditService:
    def __init__(self, settings: Settings, store: AuditStore, provider: LLMProvider | None = None,
                 client_factory: Callable[[], httpx.AsyncClient] | None = None):
        self._settings, self._store, self._provider = settings, store, provider
        self._client_factory = client_factory or self._default_client

    def _default_client(self) -> httpx.AsyncClient:
        # follow_redirects=False on purpose: our fetcher validates every redirect hop (SSRF).
        return httpx.AsyncClient(follow_redirects=False,
                                 limits=httpx.Limits(max_connections=self._settings.concurrency * 2))

    def get(self, audit_id: str) -> AuditResponse | None:
        return self._store.get(audit_id)

    @property
    def llm_configured(self) -> bool:
        return self._provider is not None

    async def _crawl(self, start_url: str):
        async with self._client_factory() as client:
            crawl = await crawl_site(start_url, client, self._settings)
            if not crawl.ok_pages:
                reasons = {p.outcome for p in crawl.pages}
                raise AuditFailedError("The website could not be audited: no HTML page could be fetched "
                                       f"from the starting URL (outcome: {', '.join(sorted(reasons)) or 'none'}).")
            statuses, extra_checks = await check_internal_links(client, crawl, self._settings)
        return crawl, statuses, extra_checks

    async def run(self, raw_url: str) -> AuditResponse:
        start_url = await validate_public_url(raw_url)  # raises on invalid/unsafe input
        try:
            crawl, statuses, extra_checks = await asyncio.wait_for(self._crawl(start_url), self._settings.audit_timeout)
        except asyncio.TimeoutError as exc:
            raise AuditFailedError("The audit timed out before the crawl finished.") from exc

        pages = [ParsedPage(p.url, p.soup) for p in crawl.ok_pages if p.soup is not None]
        access = {agent: crawl.robots.allowed(crawl.start_url, agent) for agent in AI_CRAWLERS}
        metrics = [
            analyze_title_meta(pages),
            analyze_broken_links(statuses),
            analyze_headings(pages),
            analyze_structured_data(pages),
            analyze_ai_readiness(pages, access),
        ]
        score = calculate_overall_score(metrics)  # deterministic; the LLM never sees this step's code
        link_issues = build_link_issues(statuses)
        broken = [l for l in link_issues if l.status == "broken"]
        unverified = [l for l in link_issues if l.status == "unverified"]
        unverified_targets = sum(1 for s in statuses if s.status == "unverified")

        failed = [p for p in crawl.pages if p.outcome not in {"ok", "duplicate_redirect"}]
        stats = CrawlStats(
            pages_attempted=len(crawl.pages), pages_analyzed=len(pages), pages_failed=len(failed),
            pages_skipped=len(crawl.skipped), max_pages=self._settings.max_pages, max_depth=self._settings.max_depth,
            page_limit_reached=crawl.page_limit_reached, depth_limit_reached=crawl.depth_limit_reached,
            unique_internal_links=len(crawl.link_sources), links_checked_over_http=extra_checks,
            duration_seconds=crawl.duration_seconds, robots_txt=crawl.robots.note,
        )
        evidence = build_evidence(crawl.start_url, stats, metrics, score, broken, unverified)
        recommendations, ai_status = await generate_recommendations(self._provider, evidence)

        audit = AuditResponse(
            audit_id=uuid.uuid4().hex, created_at=datetime.now(timezone.utc), starting_url=crawl.start_url,
            crawl=stats,
            pages=[PageSummary(url=p.url, depth=p.depth, status_code=p.status_code, outcome=p.outcome, error=p.error) for p in crawl.pages],
            skipped_pages=[SkippedPage(url=s.url, depth=s.depth, reason=s.reason) for s in crawl.skipped],
            limitations=_limitations(crawl, unverified_targets),
            metrics=metrics, score=score, broken_links=broken, unverified_links=unverified,
            ai_status=ai_status, ai_recommendations=recommendations,
        )
        self._store.save(audit)
        return audit
