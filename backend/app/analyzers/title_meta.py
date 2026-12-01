"""Metric 1: title tag and meta description (assignment thresholds: 30-60 / 70-160 chars)."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup
from pydantic import BaseModel

from app.analyzers.common import ParsedPage, average, clean_text, make_issue, not_evaluated
from app.models.schemas import MetricResult

KEY, NAME = "title_meta", "Title & Meta Description"
TITLE_RANGE = (30, 60)
DESCRIPTION_RANGE = (70, 160)
POINTS = {"within_range": 50, "too_short": 25, "too_long": 25, "missing": 0}  # per element, 2 elements = 100


class PageTitleMeta(BaseModel):
    url: str
    title: str | None
    title_length: int
    title_status: str
    meta_description: str | None
    meta_description_length: int
    meta_description_status: str
    page_score: float


def classify_length(length: int, low: int, high: int) -> str:
    if length == 0:
        return "missing"
    if length < low:
        return "too_short"
    if length > high:
        return "too_long"
    return "within_range"


def extract_title_meta(url: str, soup: BeautifulSoup) -> PageTitleMeta:
    title_tag = soup.find("title")
    title = clean_text(title_tag.get_text()) if title_tag else ""
    desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    description = clean_text(str(desc_tag.get("content", ""))) if desc_tag else ""

    title_status = classify_length(len(title), *TITLE_RANGE)
    desc_status = classify_length(len(description), *DESCRIPTION_RANGE)
    return PageTitleMeta(
        url=url,
        title=title or None,
        title_length=len(title),
        title_status=title_status,
        meta_description=description or None,
        meta_description_length=len(description),
        meta_description_status=desc_status,
        page_score=float(POINTS[title_status] + POINTS[desc_status]),
    )


def analyze_title_meta(pages: list[ParsedPage]) -> MetricResult:
    if not pages:
        return not_evaluated(KEY, NAME, "No HTML pages were available to analyze.")
    rows = [extract_title_meta(p.url, p.soup) for p in pages]
    score = average([r.page_score for r in rows])

    def urls(attr: str, status: str) -> list[str]:
        return [r.url for r in rows if getattr(r, attr) == status]

    candidates = [
        ("missing_title", "Pages with no <title>", urls("title_status", "missing")),
        ("title_too_short", f"Titles shorter than {TITLE_RANGE[0]} characters", urls("title_status", "too_short")),
        ("title_too_long", f"Titles longer than {TITLE_RANGE[1]} characters", urls("title_status", "too_long")),
        ("missing_description", "Pages with no meta description", urls("meta_description_status", "missing")),
        ("description_too_short", f"Meta descriptions shorter than {DESCRIPTION_RANGE[0]} characters", urls("meta_description_status", "too_short")),
        ("description_too_long", f"Meta descriptions longer than {DESCRIPTION_RANGE[1]} characters", urls("meta_description_status", "too_long")),
    ]
    issues = [i for i in (make_issue(*c) for c in candidates) if i]
    fully_ok = sum(1 for r in rows if r.title_status == r.meta_description_status == "within_range")
    return MetricResult(
        key=KEY, name=NAME, status="evaluated", score=score, passed=fully_ok == len(rows),
        summary=f"{fully_ok} of {len(rows)} pages have both title and meta description within the recommended length.",
        pages_evaluated=len(rows), issues=issues,
        details={"pages": [r.model_dump() for r in rows], "pass_threshold_pages": fully_ok,
                 "title_range": TITLE_RANGE, "description_range": DESCRIPTION_RANGE},
    )
