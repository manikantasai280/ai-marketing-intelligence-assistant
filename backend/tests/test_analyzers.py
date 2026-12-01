import pytest
from bs4 import BeautifulSoup

from app.analyzers.ai_readiness import analyze_ai_readiness, analyze_page_ai
from app.analyzers.common import ParsedPage
from app.analyzers.headings import analyze_headings, analyze_page_headings
from app.analyzers.structured_data import analyze_structured_data, extract_jsonld
from app.analyzers.title_meta import analyze_title_meta, classify_length, extract_title_meta


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


# ---------- Metric 1: title & meta ----------
@pytest.mark.parametrize("length,expected", [(0, "missing"), (29, "too_short"), (30, "within_range"), (60, "within_range"), (61, "too_long")])
def test_title_boundaries(length, expected):
    assert classify_length(length, 30, 60) == expected


@pytest.mark.parametrize("length,expected", [(0, "missing"), (69, "too_short"), (70, "within_range"), (160, "within_range"), (161, "too_long")])
def test_description_boundaries(length, expected):
    assert classify_length(length, 70, 160) == expected


def test_title_meta_extraction_uses_real_lengths():
    title, desc = "T" * 45, "d" * 100
    row = extract_title_meta("https://e.com/", soup(f'<title> {title} </title><META NAME="Description" content="{desc}">'))
    assert (row.title_length, row.meta_description_length) == (45, 100)
    assert row.title_status == row.meta_description_status == "within_range" and row.page_score == 100


def test_missing_title_and_description_score_zero_and_metric_fails():
    result = analyze_title_meta([ParsedPage("https://e.com/", soup("<html><body>hi</body></html>"))])
    assert result.score == 0 and result.passed is False
    assert {i.code for i in result.issues} == {"missing_title", "missing_description"}


def test_title_meta_not_evaluated_without_pages():
    result = analyze_title_meta([])
    assert result.status == "not_evaluated" and result.score is None


# ---------- Metric 3: headings ----------
def test_clean_headings_score_100():
    row = analyze_page_headings("u", soup("<h1>A</h1><h2>B</h2><h3>C</h3><h2>D</h2>"))
    assert row.page_score == 100 and row.problems == []


def test_heading_problems_are_detected_and_penalised():
    row = analyze_page_headings("u", soup("<h2>Only</h2><h4>Skipped</h4><h3></h3>"))
    assert set(row.problems) == {"no_h1", "skipped_level", "empty_heading"}
    assert row.page_score == 100 - 40 - 15 - 15
    assert row.hierarchy_issues == ["h2->h4"]


def test_multiple_h1_and_no_h2():
    row = analyze_page_headings("u", soup("<h1>A</h1><h1>B</h1>"))
    assert set(row.problems) == {"multiple_h1", "no_h2"} and row.page_score == 70


def test_headings_metric_averages_pages():
    pages = [ParsedPage("a", soup("<h1>A</h1><h2>B</h2>")), ParsedPage("b", soup("<p>none</p>"))]
    assert analyze_headings(pages).score == (100 + 50) / 2


# ---------- Metric 4: structured data ----------
def test_jsonld_types_including_graph_and_schema_urls():
    html = ('<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"Organization"},'
            '{"@type":["Product","Thing"]},{"@type":"https://schema.org/BreadcrumbList"}]}</script>')
    row = extract_jsonld("u", soup(html))
    assert row.blocks_valid == 1 and {"Organization", "Product", "BreadcrumbList"} <= set(row.types)


def test_malformed_jsonld_is_reported_not_crashing():
    html = '<script type="application/ld+json">{"@type": "Product",}</script><script type="application/ld+json"></script>'
    row = extract_jsonld("u", soup(html))
    assert row.blocks_total == 2 and row.blocks_malformed == 2 and row.blocks_valid == 0 and len(row.errors) == 2
    result = analyze_structured_data([ParsedPage("u", soup(html))])
    assert result.score == 0 and any(i.code == "malformed_json_ld" for i in result.issues)


def test_structured_data_score_formula():
    html = ('<script type="application/ld+json">{"@type":"Organization"}</script>')
    result = analyze_structured_data([ParsedPage("u", soup(html))])
    assert result.score == 60 + 6 + 10  # coverage + one key type + validity
    assert result.details["key_types_missing"] == ["WebSite", "Product", "Article", "BreadcrumbList"]


def test_no_jsonld_scores_zero():
    assert analyze_structured_data([ParsedPage("u", soup("<p>x</p>"))]).score == 0


# ---------- Metric 5: AI readiness ----------
RICH = ('<html><head><title>t</title><meta name="description" content="d"><link rel="canonical" href="/">'
        '<meta property="og:site_name" content="Acme"><meta property="og:title" content="x"></head><body><main>'
        '<h1>Acme project planning software</h1><h2>Features for planning teams</h2><h2>Pricing and plans</h2>'
        + "<p>" + "useful words " * 100 + "</p><p>b</p><p>c</p><ul><li>x</li></ul></main></body></html>")


def test_rich_page_scores_much_higher_than_thin_page():
    rich = analyze_page_ai("r", soup(RICH))
    thin = analyze_page_ai("t", soup("<html><body><div>Hi</div></body></html>"))
    assert rich.page_score >= 90 and thin.page_score < 10


def test_ai_readiness_is_deterministic_and_reports_crawler_access():
    pages = [ParsedPage("r", soup(RICH))]
    a, b = analyze_ai_readiness(pages, {"GPTBot": False}), analyze_ai_readiness(pages, {"GPTBot": False})
    assert a.model_dump() == b.model_dump() and "GPTBot" in a.summary


def test_ai_readiness_does_not_mutate_the_shared_soup():
    s = soup(RICH)
    before = str(s)
    analyze_page_ai("r", s)
    assert str(s) == before
