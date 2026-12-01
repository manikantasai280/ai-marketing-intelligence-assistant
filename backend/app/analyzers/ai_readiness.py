"""Metric 5: AI search readiness (heuristic).

IMPORTANT: this measures observable content/structure signals that make a page easier for AI
search systems (ChatGPT search, Perplexity, Google AI Overviews) to read and quote. It does NOT
predict whether any of them will actually cite or rank the site.
"""
from __future__ import annotations

import copy

from bs4 import BeautifulSoup
from pydantic import BaseModel

from app.analyzers.common import PASS_THRESHOLD, ParsedPage, average, clean_text, make_issue, not_evaluated
from app.analyzers.structured_data import extract_jsonld
from app.models.schemas import MetricResult

KEY, NAME = "ai_readiness", "AI Search Readiness"
# Maximum points per sub-check (sum = 100)
MAX_POINTS = {
    "extractable_text": 25, "main_content": 10, "descriptive_headings": 15, "product_info": 10,
    "brand_info": 10, "readable_structure": 15, "useful_metadata": 15,
}
TARGET_WORDS = 300
GENERIC_HEADINGS = {"home", "welcome", "untitled", "menu", "more", "click here", "read more", "learn more",
                    "overview", "introduction", "title", "heading", "details"}
PRODUCT_TERMS = ("pricing", "price", "features", "plans", "free trial", "demo", "buy", "add to cart",
                 "how it works", "solutions", "services", "product", "integrations", "get started")
PRODUCT_TYPES = {"Product", "Service", "SoftwareApplication", "Offer", "WebApplication", "MobileApplication"}
BRAND_TYPES = {"Organization", "Corporation", "WebSite", "LocalBusiness"}
AI_CRAWLERS = ["GPTBot", "PerplexityBot", "Google-Extended", "ClaudeBot"]


class PageAIReadiness(BaseModel):
    url: str
    word_count: int
    checks: dict[str, float]  # points earned per sub-check
    page_score: float


def main_text(soup: BeautifulSoup) -> str:
    """Visible text of the main content area (boilerplate such as nav/footer removed)."""
    clone = copy.copy(soup)  # copy: decompose() would otherwise damage the shared tree
    for tag in clone(["script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg"]):
        tag.decompose()
    root = clone.find("main") or clone.find("article") or clone.body or clone
    return clean_text(root.get_text(" "))


def _has_meta(soup: BeautifulSoup, **attrs: str) -> bool:
    tag = soup.find("meta", attrs=attrs)
    return bool(tag and clean_text(str(tag.get("content", ""))))


def analyze_page_ai(url: str, soup: BeautifulSoup) -> PageAIReadiness:
    text = main_text(soup)
    words = len(text.split())
    lowered = text.lower()
    ld = extract_jsonld(url, soup)
    ld_types = set(ld.types)

    headings = [clean_text(h.get_text()) for h in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])]
    headings = [h for h in headings if h]
    descriptive = [h for h in headings if len(h.split()) >= 2 and h.lower() not in GENERIC_HEADINGS]

    term_hits = sum(1 for term in PRODUCT_TERMS if term in lowered)
    paragraphs = len(soup.find_all("p"))
    h2_count = len(soup.find_all("h2"))

    checks = {
        "extractable_text": MAX_POINTS["extractable_text"] * min(words / TARGET_WORDS, 1.0),
        "main_content": 10.0 if (soup.find(["main", "article"]) or soup.find(attrs={"role": "main"})) else 0.0,
        "descriptive_headings": MAX_POINTS["descriptive_headings"] * len(descriptive) / len(headings) if headings else 0.0,
        "product_info": 10.0 if (ld_types & PRODUCT_TYPES or term_hits >= 2) else (5.0 if term_hits == 1 else 0.0),
        "brand_info": 10.0 if (ld_types & BRAND_TYPES or _has_meta(soup, property="og:site_name")) else 0.0,
        "readable_structure": (8.0 if paragraphs >= 3 else 4.0 if paragraphs >= 1 else 0.0)
        + (7.0 if (soup.find(["ul", "ol", "table"]) or h2_count >= 2) else 0.0),
        "useful_metadata": (5.0 if _has_meta(soup, name="description") else 0.0)
        + (5.0 if soup.find("link", rel="canonical") else 0.0)
        + (5.0 if (_has_meta(soup, property="og:title") or _has_meta(soup, property="og:description")) else 0.0),
    }
    checks = {k: round(v, 2) for k, v in checks.items()}
    return PageAIReadiness(url=url, word_count=words, checks=checks, page_score=round(sum(checks.values()), 1))


def analyze_ai_readiness(pages: list[ParsedPage], crawler_access: dict[str, bool] | None = None) -> MetricResult:
    if not pages:
        return not_evaluated(KEY, NAME, "No HTML pages were available to analyze.")
    rows = [analyze_page_ai(p.url, p.soup) for p in pages]
    score = average([r.page_score for r in rows])

    descriptions = {
        "extractable_text": "Pages with little extractable main text (<150 words)",
        "main_content": "Pages without a <main>/<article> content landmark",
        "descriptive_headings": "Pages whose headings are mostly generic or one-word",
        "product_info": "Pages with no clear product/service signals",
        "brand_info": "Pages with no organization/brand signal (JSON-LD or og:site_name)",
        "readable_structure": "Pages with weak readable structure (few paragraphs, no lists/subheadings)",
        "useful_metadata": "Pages missing description, canonical or Open Graph metadata",
    }
    issues = [i for i in (
        make_issue(f"weak_{check}", text, [r.url for r in rows if r.checks[check] < MAX_POINTS[check] * 0.5])
        for check, text in descriptions.items()
    ) if i]
    averages = {c: round(sum(r.checks[c] for r in rows) / len(rows), 1) for c in MAX_POINTS}
    blocked = [a for a, ok in (crawler_access or {}).items() if not ok]
    summary = f"Average readiness {score}/100 across {len(rows)} pages."
    if blocked:
        summary += f" robots.txt blocks AI crawlers: {', '.join(blocked)}."
    return MetricResult(
        key=KEY, name=NAME, status="evaluated", score=score, passed=score >= PASS_THRESHOLD, summary=summary,
        pages_evaluated=len(rows), issues=issues,
        details={"pages": [r.model_dump() for r in rows], "max_points": MAX_POINTS, "subcheck_averages": averages,
                 "ai_crawler_access_informational": crawler_access or {},
                 "note": "Heuristic of observable signals. Does not predict ChatGPT/Perplexity/Google AI citations or rankings."},
    )
