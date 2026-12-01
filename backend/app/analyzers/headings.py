"""Metric 3: heading structure (H1 presence/count, H2s, empty headings, skipped levels)."""
from __future__ import annotations

from pydantic import BaseModel

from app.analyzers.common import PASS_THRESHOLD, ParsedPage, average, clean_text, make_issue, not_evaluated
from app.models.schemas import MetricResult

KEY, NAME = "headings", "Heading Structure"
HEADING_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
# Points lost per problem, starting from 100 per page (floor 0).
PENALTY = {"no_h1": 40, "multiple_h1": 20, "no_h2": 10, "empty_heading": 15, "skipped_level": 15}


class PageHeadings(BaseModel):
    url: str
    h1_count: int
    h2_count: int
    empty_headings: int
    hierarchy_issues: list[str]
    problems: list[str]
    page_score: float


def analyze_page_headings(url: str, soup) -> PageHeadings:
    headings = [(int(tag.name[1]), clean_text(tag.get_text())) for tag in soup.find_all(HEADING_TAGS)]
    h1_count = sum(1 for level, _ in headings if level == 1)
    h2_count = sum(1 for level, _ in headings if level == 2)
    empty = sum(1 for _, text in headings if not text)
    # Going DOWN the outline must not skip a level (h2 -> h4). Going back up is always fine.
    skips = [f"h{a}->h{b}" for (a, _), (b, _) in zip(headings, headings[1:]) if b > a + 1]

    problems: list[str] = []
    if h1_count == 0:
        problems.append("no_h1")
    if h1_count > 1:
        problems.append("multiple_h1")
    if h2_count == 0:
        problems.append("no_h2")
    if empty:
        problems.append("empty_heading")
    if skips:
        problems.append("skipped_level")
    score = max(0.0, 100.0 - sum(PENALTY[p] for p in problems))
    return PageHeadings(url=url, h1_count=h1_count, h2_count=h2_count, empty_headings=empty,
                        hierarchy_issues=skips, problems=problems, page_score=score)


def analyze_headings(pages: list[ParsedPage]) -> MetricResult:
    if not pages:
        return not_evaluated(KEY, NAME, "No HTML pages were available to analyze.")
    rows = [analyze_page_headings(p.url, p.soup) for p in pages]
    score = average([r.page_score for r in rows])
    labels = {
        "no_h1": "Pages without an H1", "multiple_h1": "Pages with more than one H1",
        "no_h2": "Pages without any H2", "empty_heading": "Pages with empty heading tags",
        "skipped_level": "Pages that skip a heading level (e.g. H2 -> H4)",
    }
    issues = [i for i in (make_issue(code, text, [r.url for r in rows if code in r.problems]) for code, text in labels.items()) if i]
    clean = sum(1 for r in rows if not r.problems)
    return MetricResult(
        key=KEY, name=NAME, status="evaluated", score=score, passed=score >= PASS_THRESHOLD,
        summary=f"{clean} of {len(rows)} pages have a clean heading structure (exactly one H1, at least one H2, no empty or skipped headings).",
        pages_evaluated=len(rows), issues=issues,
        details={"pages": [r.model_dump() for r in rows], "penalties": PENALTY},
    )
