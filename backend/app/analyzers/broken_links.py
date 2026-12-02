"""Metric 2: broken internal links (HTTP 4xx/5xx). Unreachable links are 'unverified', not broken."""
from __future__ import annotations

from app.analyzers.common import make_issue, not_evaluated
from app.crawler.link_checker import LinkStatus
from app.models.schemas import LinkIssue, MetricResult

KEY, NAME = "broken_links", "Broken Internal Links"
BROKEN_PENALTY = 10.0      # points lost per broken destination
UNVERIFIED_PENALTY = 3.0   # points lost per destination we tried but could not verify (timeout/network)
NOT_CHECKED_CAP = 90.0     # max score if some links were skipped by robots.txt / our check limit


def build_link_issues(statuses: list[LinkStatus]) -> list[LinkIssue]:
    """One row per (source page, destination) for every broken/unverified link."""
    rows: list[LinkIssue] = []
    for s in statuses:
        if s.status == "healthy":
            continue
        for source in s.sources:
            rows.append(LinkIssue(source_page=source, destination_url=s.url, status=s.status,  # type: ignore[arg-type]
                                  http_status=s.http_status, error=s.error))
    return rows


def analyze_broken_links(statuses: list[LinkStatus]) -> MetricResult:
    if not statuses:
        return not_evaluated(KEY, NAME, "No internal links were found on the crawled pages (navigation may be rendered by JavaScript).")
    broken = [s for s in statuses if s.status == "broken"]
    unverified = [s for s in statuses if s.status == "unverified"]
    failed_checks = [s for s in unverified if s.checked]
    not_checked = [s for s in unverified if not s.checked]
    healthy = len(statuses) - len(broken) - len(unverified)
    # Links we tried and could not verify cost points. Links WE skipped (robots.txt, check limit) do not
    # punish the site for our own limits, but they prevent a perfect score: we cannot claim they work.
    score = max(0.0, 100.0 - BROKEN_PENALTY * len(broken) - UNVERIFIED_PENALTY * len(failed_checks))
    if not_checked:
        score = min(score, NOT_CHECKED_CAP)
    passed = True if not broken and not unverified else (False if broken else None)
    summary = (f"{len(broken)} broken, {len(unverified)} unverified ({len(not_checked)} not checked by choice) and {healthy} healthy "
               f"of {len(statuses)} unique internal link destinations.")
    issues = [i for i in (
        make_issue("broken_link", "Internal destinations returning HTTP 4xx/5xx", [s.url for s in broken]),
        make_issue("unverified_link", "Internal destinations that could not be verified (timeout, network error, robots.txt, limit)", [s.url for s in unverified]),
    ) if i]
    return MetricResult(
        key=KEY, name=NAME, status="evaluated", score=round(score, 1), passed=passed, summary=summary,
        pages_evaluated=len({src for s in statuses for src in s.sources}), issues=issues,
        details={"unique_destinations": len(statuses), "healthy": healthy, "broken": len(broken),
                 "unverified": len(unverified), "not_checked": len(not_checked), "score_cap_if_not_checked": NOT_CHECKED_CAP, "penalties": {"per_broken": BROKEN_PENALTY, "per_unverified": UNVERIFIED_PENALTY}},
    )
