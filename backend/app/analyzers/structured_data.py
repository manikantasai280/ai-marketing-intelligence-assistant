"""Metric 4: structured data (JSON-LD presence, validity and Schema.org types).

NOTE: this is basic detection. We check that JSON-LD exists, parses as JSON and which
@type values it declares. We do NOT validate against the full Schema.org vocabulary or
Google's rich-result requirements.
"""
from __future__ import annotations

import json
from typing import Any

from bs4 import BeautifulSoup
from pydantic import BaseModel

from app.analyzers.common import PASS_THRESHOLD, ParsedPage, make_issue, not_evaluated
from app.models.schemas import Issue, MetricResult

KEY, NAME = "structured_data", "Structured Data (JSON-LD)"
KEY_TYPES = ["Organization", "WebSite", "Product", "Article", "BreadcrumbList"]
TYPE_ALIASES = {  # sub-types that count as a key type
    "Corporation": "Organization", "NewsArticle": "Article", "BlogPosting": "Article", "TechArticle": "Article",
}
# Score weights (sum = 100)
COVERAGE_POINTS, TYPE_POINTS_EACH, VALIDITY_POINTS = 60.0, 6.0, 10.0


class PageStructuredData(BaseModel):
    url: str
    blocks_total: int
    blocks_valid: int
    blocks_malformed: int
    types: list[str]
    errors: list[str]


def _collect_types(node: Any, found: set[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _collect_types(item, found)
    elif isinstance(node, dict):
        declared = node.get("@type")
        for t in ([declared] if isinstance(declared, str) else declared if isinstance(declared, list) else []):
            if isinstance(t, str):
                name = t.rstrip("/").rsplit("/", 1)[-1]  # "https://schema.org/Product" -> "Product"
                found.add(name)
        for value in node.values():  # covers @graph and nested objects
            _collect_types(value, found)


def extract_jsonld(url: str, soup: BeautifulSoup) -> PageStructuredData:
    total = valid = 0
    types: set[str] = set()
    errors: list[str] = []
    for script in soup.find_all("script", attrs={"type": lambda t: bool(t) and "ld+json" in t.lower()}):
        total += 1
        raw = (script.string or script.get_text() or "").strip()
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append(f"Malformed JSON-LD block #{total}: {exc}" if raw else f"Empty JSON-LD block #{total}")
            continue
        valid += 1
        _collect_types(data, types)
    return PageStructuredData(url=url, blocks_total=total, blocks_valid=valid, blocks_malformed=total - valid,
                              types=sorted(types), errors=errors)


def key_types_of(types: list[str]) -> set[str]:
    return {TYPE_ALIASES.get(t, t) for t in types} & set(KEY_TYPES)


def analyze_structured_data(pages: list[ParsedPage]) -> MetricResult:
    if not pages:
        return not_evaluated(KEY, NAME, "No HTML pages were available to analyze.")
    rows = [extract_jsonld(p.url, p.soup) for p in pages]
    with_valid = [r for r in rows if r.blocks_valid > 0]
    blocks_total = sum(r.blocks_total for r in rows)
    blocks_valid = sum(r.blocks_valid for r in rows)
    found_types = set().union(*(key_types_of(r.types) for r in rows))

    coverage = COVERAGE_POINTS * len(with_valid) / len(rows)
    types_pts = TYPE_POINTS_EACH * len(found_types)
    validity = VALIDITY_POINTS * blocks_valid / blocks_total if blocks_total else 0.0
    score = round(coverage + types_pts + validity, 1)

    where = {t: [r.url for r in rows if t in key_types_of(r.types)][:5] for t in sorted(found_types)}
    missing_types = [t for t in KEY_TYPES if t not in found_types]
    issues = [i for i in (
        make_issue("no_json_ld", "Pages with no valid JSON-LD", [r.url for r in rows if r.blocks_valid == 0 and r.blocks_malformed == 0]),
        make_issue("malformed_json_ld", "Pages with malformed JSON-LD", [r.url for r in rows if r.blocks_malformed > 0]),
    ) if i]
    if missing_types:  # site-level finding, not tied to one URL
        issues.append(Issue(code="missing_key_types", description="Key Schema.org types not found anywhere on the crawled pages: " + ", ".join(missing_types),
                            count=len(missing_types), urls=[]))
    return MetricResult(
        key=KEY, name=NAME, status="evaluated", score=score, passed=score >= PASS_THRESHOLD,
        summary=f"{len(with_valid)} of {len(rows)} pages have valid JSON-LD; key types found: {', '.join(sorted(found_types)) or 'none'}.",
        pages_evaluated=len(rows), issues=issues,
        details={"pages": [r.model_dump() for r in rows], "key_types_found": where, "key_types_missing": missing_types,
                 "score_parts": {"coverage": round(coverage, 1), "key_types": round(types_pts, 1), "validity": round(validity, 1)},
                 "note": "Basic JSON-LD detection only; not full Schema.org validation."},
    )
