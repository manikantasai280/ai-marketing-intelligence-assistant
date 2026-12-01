"""Build the evidence packet sent to the LLM.

Only facts that our deterministic code produced go in. We deliberately send lengths/statuses
rather than raw page text, which keeps the prompt small and limits prompt-injection from
website content.
"""
from __future__ import annotations

from typing import Any

from app.models.schemas import CrawlStats, LinkIssue, MetricResult, OverallScore

MAX_BROKEN_IN_EVIDENCE = 15


def _short(url: str, limit: int = 200) -> str:
    return url if len(url) <= limit else url[:limit]


def build_evidence(start_url: str, crawl: CrawlStats, metrics: list[MetricResult], score: OverallScore,
                   broken: list[LinkIssue], unverified: list[LinkIssue]) -> dict[str, Any]:
    return {
        "website": start_url,
        "overall_score": score.score,
        "grade": score.grade,
        "crawl": {"pages_analyzed": crawl.pages_analyzed, "page_limit_reached": crawl.page_limit_reached,
                  "depth_limit_reached": crawl.depth_limit_reached, "max_pages": crawl.max_pages, "max_depth": crawl.max_depth},
        "metrics": [{
            "key": m.key, "name": m.name, "score": m.score, "status": m.status, "summary": m.summary,
            "issues": [{"code": i.code, "description": i.description, "count": i.count, "urls": [_short(u) for u in i.urls]}
                       for i in m.issues],
        } for m in metrics],
        "broken_links": [{"source_page": _short(b.source_page), "destination": _short(b.destination_url), "http_status": b.http_status}
                         for b in broken[:MAX_BROKEN_IN_EVIDENCE]],
        "unverified_link_count": len(unverified),
    }


def allowed_urls(evidence: dict[str, Any]) -> set[str]:
    """Every URL that appears in the evidence. Recommendations may only cite these."""
    urls: set[str] = {evidence["website"]}
    for metric in evidence["metrics"]:
        for issue in metric["issues"]:
            urls.update(issue["urls"])
    for link in evidence["broken_links"]:
        urls.update({link["source_page"], link["destination"]})
    return urls
