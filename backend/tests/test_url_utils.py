import pytest

from app.crawler.url_utils import extract_internal_links, looks_like_html_page, normalize_url
from bs4 import BeautifulSoup


@pytest.mark.parametrize("raw,base,expected", [
    ("HTTPS://Example.COM/About/", None, "https://example.com/About"),
    ("https://example.com", None, "https://example.com/"),
    ("https://example.com/a#section", None, "https://example.com/a"),
    ("https://example.com:443/a", None, "https://example.com/a"),
    ("https://example.com:8080/a", None, "https://example.com:8080/a"),
    ("/pricing", "https://example.com/blog/post", "https://example.com/pricing"),
    ("../x", "https://example.com/a/b/c", "https://example.com/a/x"),
    ("https://example.com/p?utm_source=x&b=2&a=1&gclid=zz", None, "https://example.com/p?a=1&b=2"),
    ("https://example.com/p?id=1", None, "https://example.com/p?id=1"),  # meaningful params kept
    ("https://example.com/p?id=1", None, "https://example.com/p?id=1"),
])
def test_normalize_url(raw, base, expected):
    assert normalize_url(raw, base) == expected


@pytest.mark.parametrize("raw", ["mailto:a@b.com", "tel:+123", "javascript:void(0)", "ftp://x.com/f"])
def test_non_http_links_are_not_crawlable(raw):
    assert normalize_url(raw, "https://example.com/") is None


def test_distinct_query_values_are_not_merged():
    assert normalize_url("https://e.com/p?id=1") != normalize_url("https://e.com/p?id=2")


def test_extract_internal_links_ignores_external_duplicates_and_self():
    html = ('<a href="/a">1</a><a href="/a/">2</a><a href="/a#x">3</a><a href="https://other.com/z">4</a>'
            '<a href="https://blog.example.com/p">5</a><a href="mailto:x@y.z">6</a><a href="/">7</a>')
    links = extract_internal_links(BeautifulSoup(html, "html.parser"), "https://example.com/", "example.com")
    assert links == ["https://example.com/a"]


def test_looks_like_html_page():
    assert looks_like_html_page("https://e.com/about")
    assert not looks_like_html_page("https://e.com/file.pdf")
    assert not looks_like_html_page("https://e.com/img/logo.PNG")
