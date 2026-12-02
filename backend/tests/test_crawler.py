import dataclasses

import httpx
import pytest

from app.analyzers.broken_links import analyze_broken_links, build_link_issues
from app.crawler.crawler import crawl_site
from app.crawler.link_checker import check_internal_links
from conftest import html_page, make_client

HOME = "https://example.com/"


def site_urls(client) -> list[str]:
    return [u for m, u in client.requested if m == "GET" and not u.endswith("robots.txt")]


async def test_bfs_discovers_pages_level_by_level(settings):
    client = make_client({HOME: html_page(links=["/a", "/b"]), "https://example.com/a": html_page(links=["/c"]),
                          "https://example.com/b": html_page(), "https://example.com/c": html_page()})
    crawl = await crawl_site(HOME, client, settings)
    assert [(p.url, p.depth) for p in crawl.pages] == [(HOME, 0), ("https://example.com/a", 1), ("https://example.com/b", 1), ("https://example.com/c", 2)]


async def test_duplicate_urls_are_crawled_once(settings):
    client = make_client({HOME: html_page(links=["/a", "/a/", "/a#top", "/a?utm_source=news", "https://EXAMPLE.com/a"]),
                          "https://example.com/a": html_page()})
    await crawl_site(HOME, client, settings)
    assert site_urls(client).count("https://example.com/a") == 1


async def test_external_links_and_subdomains_are_not_crawled(settings):
    client = make_client({HOME: html_page(links=["https://other.com/x", "https://blog.example.com/p", "/a"]),
                          "https://example.com/a": html_page()})
    crawl = await crawl_site(HOME, client, settings)
    assert all("other.com" not in u and "blog.example.com" not in u for u in site_urls(client))
    assert "https://other.com/x" not in crawl.link_sources


async def test_page_limit_is_enforced_and_reported(settings):
    routes = {HOME: html_page(links=[f"/p{i}" for i in range(10)])}
    routes.update({f"https://example.com/p{i}": html_page() for i in range(10)})
    crawl = await crawl_site(HOME, make_client(routes), dataclasses.replace(settings, max_pages=4))
    assert len(crawl.pages) == 4 and crawl.page_limit_reached
    assert sum(1 for s in crawl.skipped if s.reason == "page_limit") == 7


async def test_depth_limit_counts_link_hops_not_path_length(settings):
    routes = {HOME: html_page(links=["/l1"]), "https://example.com/l1": html_page(links=["/l2"]),
              "https://example.com/l2": html_page(links=["/l3"]), "https://example.com/l3": html_page()}
    crawl = await crawl_site(HOME, make_client(routes), dataclasses.replace(settings, max_depth=2))
    assert max(p.depth for p in crawl.pages) == 2
    assert crawl.depth_limit_reached and [s.url for s in crawl.skipped] == ["https://example.com/l3"]


async def test_robots_txt_exclusions_are_skipped_not_audited(settings):
    client = make_client({HOME: html_page(links=["/private/x", "/ok"]), "https://example.com/ok": html_page(),
                          "https://example.com/robots.txt": (200, {"content-type": "text/plain"}, "User-agent: *\nDisallow: /private")})
    crawl = await crawl_site(HOME, client, settings)
    assert "https://example.com/private/x" not in site_urls(client)
    assert [s.reason for s in crawl.skipped] == ["blocked_by_robots_txt"]
    assert all("private" not in p.url for p in crawl.ok_pages)


@pytest.mark.parametrize("failure", ["server_error", "network_error"])
async def test_robots_fetch_failures_disallow_crawling(settings, failure):
    robots_response = (
        (503, {"content-type": "text/plain"}, "unavailable")
        if failure == "server_error"
        else httpx.ConnectError("refused")
    )
    client = make_client({
        HOME: html_page(links=["/private"]),
        "https://example.com/robots.txt": robots_response,
        "https://example.com/private": html_page(),
    })
    crawl = await crawl_site(HOME, client, settings)
    assert crawl.ok_pages == []
    assert [s.reason for s in crawl.skipped] == ["blocked_by_robots_txt"]
    assert "all paths disallowed" in crawl.robots.note
    assert "https://example.com/private" not in site_urls(client)


async def test_start_url_redirecting_to_www_audits_the_new_host(settings):
    client = make_client({HOME: (301, {"location": "https://www.example.com/"}, ""), "https://www.example.com/": html_page(links=["/a"]),
                          "https://www.example.com/a": html_page()})
    crawl = await crawl_site(HOME, client, settings)
    assert crawl.host == "www.example.com" and len(crawl.ok_pages) == 2 and crawl.notes


async def test_offsite_redirect_of_inner_page_is_not_analyzed(settings):
    client = make_client({HOME: html_page(links=["/go"]), "https://example.com/go": (302, {"location": "https://evil.example.org/"}, ""),
                          "https://evil.example.org/": html_page()})
    crawl = await crawl_site(HOME, client, settings)
    assert [p.outcome for p in crawl.pages] == ["ok", "off_site_redirect"]


async def test_timeout_is_classified_as_timeout(settings):
    client = make_client({HOME: html_page(links=["/slow"]), "https://example.com/slow": httpx.ReadTimeout("slow")})
    crawl = await crawl_site(HOME, client, settings)
    assert crawl.pages[1].outcome == "timeout" and crawl.pages[1].status_code is None


async def test_network_error_and_http_error_are_distinguished(settings):
    client = make_client({HOME: html_page(links=["/down", "/gone"]), "https://example.com/down": httpx.ConnectError("refused"),
                          "https://example.com/gone": (404, {}, "")})
    crawl = await crawl_site(HOME, client, settings)
    assert {p.url: p.outcome for p in crawl.pages[1:]} == {"https://example.com/down": "network", "https://example.com/gone": "http_error"}


# ---------- Metric 2: broken internal links ----------
async def run_links(routes, settings):
    client = make_client(routes)
    crawl = await crawl_site(HOME, client, settings)
    statuses, _ = await check_internal_links(client, crawl, settings)
    return {s.url: s for s in statuses}, statuses, client


async def test_broken_links_4xx_5xx_are_reported_with_source_page(settings):
    by_url, statuses, _ = await run_links({
        HOME: html_page(links=["/ok", "/missing", "/boom"]), "https://example.com/ok": html_page(),
        "https://example.com/boom": (503, {}, ""),
    }, settings)
    assert by_url["https://example.com/ok"].status == "healthy"
    assert (by_url["https://example.com/missing"].status, by_url["https://example.com/missing"].http_status) == ("broken", 404)
    assert (by_url["https://example.com/boom"].status, by_url["https://example.com/boom"].http_status) == ("broken", 503)
    rows = build_link_issues(statuses)
    assert {(r.source_page, r.destination_url) for r in rows} == {(HOME, "https://example.com/missing"), (HOME, "https://example.com/boom")}


async def test_external_broken_links_are_not_counted(settings):
    by_url, statuses, client = await run_links({HOME: html_page(links=["https://other.com/dead"])}, settings)
    assert statuses == [] and all("other.com" not in u for _, u in client.requested)
    assert analyze_broken_links(statuses).status == "not_evaluated"


async def test_unreachable_link_is_unverified_not_broken_or_healthy(settings):
    by_url, statuses, _ = await run_links({HOME: html_page(links=["/file.pdf"]), "https://example.com/file.pdf": httpx.ReadTimeout("t")}, settings)
    assert by_url["https://example.com/file.pdf"].status == "unverified"
    metric = analyze_broken_links(statuses)
    assert metric.score == 97 and metric.passed is None  # no broken links, but cannot claim a pass


async def test_head_not_allowed_falls_back_to_get(settings):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if request.url.path == "/":
            return httpx.Response(200, headers={"content-type": "text/html"}, text=html_page(links=["/doc.pdf"]))
        if request.url.path == "/doc.pdf":
            return httpx.Response(405 if request.method == "HEAD" else 200, headers={"content-type": "application/pdf"})
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    crawl = await crawl_site(HOME, client, settings)
    statuses, _ = await check_internal_links(client, crawl, settings)
    assert statuses[0].status == "healthy" and "HEAD" in calls and calls.count("GET") >= 2


async def test_zero_broken_links_scores_100_and_passes(settings):
    _, statuses, _ = await run_links({HOME: html_page(links=["/a"]), "https://example.com/a": html_page()}, settings)
    metric = analyze_broken_links(statuses)
    assert metric.score == 100 and metric.passed is True


async def test_broken_link_penalty(settings):
    _, statuses, _ = await run_links({HOME: html_page(links=["/x", "/y"])}, settings)
    metric = analyze_broken_links(statuses)
    assert metric.score == 80 and metric.passed is False


async def test_plain_paths_are_crawled_before_query_variants(settings):
    routes = {HOME: html_page(links=["/search?c=1", "/search?c=2", "/about", "/pricing"])}
    routes.update({u: html_page() for u in ["https://example.com/about", "https://example.com/pricing",
                                            "https://example.com/search?c=1", "https://example.com/search?c=2"]})
    crawl = await crawl_site(HOME, make_client(routes), dataclasses.replace(settings, max_pages=3))
    assert [p.url for p in crawl.pages] == [HOME, "https://example.com/about", "https://example.com/pricing"]


async def test_links_skipped_by_our_limit_do_not_cost_points_but_cap_score(settings):
    routes = {HOME: html_page(links=[f"/f{i}.pdf" for i in range(5)])}
    routes.update({f"https://example.com/f{i}.pdf": (200, {"content-type": "application/pdf"}, "") for i in range(5)})
    client = make_client(routes)
    limited = dataclasses.replace(settings, max_link_checks=2)
    crawl = await crawl_site(HOME, client, limited)
    statuses, extra = await check_internal_links(client, crawl, limited)
    metric = analyze_broken_links(statuses)
    assert extra == 2 and sum(not s.checked for s in statuses) == 3
    assert metric.score == 90 and metric.passed is None  # no penalty per skipped link, but never a perfect score
