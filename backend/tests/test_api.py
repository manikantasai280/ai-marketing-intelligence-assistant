import json

import httpx
import pytest

from app.ai.base import LLMError
from app.api.routes import get_audit_service
from app.main import create_app
from app.services.audit_service import AuditService
from app.services.audit_store import AuditStore
from conftest import html_page, make_client

HOME = "https://shop.example.com/"
JSONLD = '<script type="application/ld+json">{"@type":"Organization","name":"Shop"}</script>'
SITE = {
    HOME: html_page(title="Shop - Buy great widgets online today", links=["/about", "/missing"], extra_head=JSONLD),
    "https://shop.example.com/about": html_page(title="Short", h1="About us"),
}


class GoodLLM:
    name = "fake"

    async def generate_json(self, system, user):
        return json.dumps({"overall_score": 1, "recommendations": [{
            "priority": "High", "problem": "Broken link", "evidence": "One internal link returns 404",
            "affected_urls": ["https://shop.example.com/missing", "https://made-up.example/x"],
            "recommended_action": "Fix or redirect it", "expected_business_benefit": "Better UX", "estimated_effort": "Low"}]})


class BrokenLLM:
    name = "fake"

    async def generate_json(self, system, user):
        raise LLMError("provider down")


class NullLLM:
    name = "fake"

    def __init__(self):
        self.calls = 0

    async def generate_json(self, system, user):
        self.calls += 1
        return None


def build_app(settings, routes, provider=None):
    app = create_app()
    service = AuditService(settings, AuditStore(settings.storage_dir), provider, client_factory=lambda: make_client(routes))
    app.dependency_overrides[get_audit_service] = lambda: service
    return app


def api(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


async def test_health(settings):
    async with api(build_app(settings, SITE)) as c:
        response = await c.get("/health")
    assert response.status_code == 200 and response.json() == {"status": "ok", "llm_configured": False}


@pytest.mark.parametrize("body,code", [
    ({}, "invalid_request"), ({"url": ""}, "invalid_request"), ({"url": 123}, "invalid_request"),
    ({"url": "ftp://example.com"}, "unsupported_scheme"), ({"url": "not a url"}, "invalid_url"),
    ({"url": "http://127.0.0.1:8000"}, "url_blocked"), ({"url": "http://169.254.169.254/"}, "url_blocked"),
])
async def test_invalid_requests_return_clear_errors(settings, body, code):
    async with api(build_app(settings, SITE)) as c:
        response = await c.post("/api/audits", json=body)
    assert response.status_code in (400, 422)
    assert response.json()["error"]["code"] == code and response.json()["error"]["message"]


async def test_non_json_body_is_rejected(settings):
    async with api(build_app(settings, SITE)) as c:
        response = await c.post("/api/audits", content="garbage", headers={"content-type": "application/json"})
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_request"


async def test_full_audit_works_without_llm_key(settings):
    async with api(build_app(settings, SITE)) as c:
        response = await c.post("/api/audits", json={"url": "shop.example.com"})
        body = response.json()
        assert response.status_code == 200
        assert [m["key"] for m in body["metrics"]] == ["title_meta", "broken_links", "headings", "structured_data", "ai_readiness"]
        assert body["score"]["score"] is not None and body["score"]["complete"] is True
        assert body["ai_status"]["status"] == "not_configured" and body["ai_recommendations"] == []
        assert [(b["source_page"], b["destination_url"], b["http_status"]) for b in body["broken_links"]] == [(HOME, "https://shop.example.com/missing", 404)]
        assert body["crawl"]["pages_analyzed"] == 2 and body["limitations"]
        fetched = await c.get(f"/api/audits/{body['audit_id']}")  # stored history
        assert fetched.status_code == 200 and fetched.json()["score"] == body["score"]


async def test_scores_are_identical_with_and_without_llm(settings):
    async with api(build_app(settings, SITE)) as c1, api(build_app(settings, SITE, GoodLLM())) as c2:
        plain = (await c1.post("/api/audits", json={"url": HOME})).json()
        with_ai = (await c2.post("/api/audits", json={"url": HOME})).json()
    assert plain["score"] == with_ai["score"] and plain["metrics"] == with_ai["metrics"]
    assert with_ai["score"]["score"] != 1
    assert with_ai["ai_status"]["status"] == "available"
    assert with_ai["ai_recommendations"][0]["affected_urls"] == ["https://shop.example.com/missing"]  # invented URL dropped


async def test_llm_failure_preserves_deterministic_audit(settings):
    async with api(build_app(settings, SITE, BrokenLLM())) as c:
        response = await c.post("/api/audits", json={"url": HOME})
    body = response.json()
    assert response.status_code == 200 and body["score"]["score"] is not None
    assert body["ai_status"]["status"] == "failed" and body["ai_recommendations"] == []


async def test_null_llm_response_preserves_deterministic_audit(settings):
    provider = NullLLM()
    async with api(build_app(settings, SITE, provider)) as c:
        response = await c.post("/api/audits", json={"url": HOME})
    body = response.json()
    assert response.status_code == 200 and body["score"]["score"] is not None
    assert body["ai_status"]["status"] == "failed" and body["ai_recommendations"] == []
    assert provider.calls == 2


async def test_unreachable_site_returns_502_with_clear_message(settings):
    import httpx as hx
    routes = {HOME: hx.ConnectError("refused")}
    async with api(build_app(settings, routes)) as c:
        response = await c.post("/api/audits", json={"url": HOME})
    assert response.status_code == 502 and response.json()["error"]["code"] == "site_unreachable"


async def test_start_page_404_is_a_failed_audit_not_a_perfect_score(settings):
    async with api(build_app(settings, {})) as c:
        response = await c.post("/api/audits", json={"url": HOME})
    assert response.status_code == 502


async def test_unknown_and_malicious_audit_ids_return_404(settings):
    async with api(build_app(settings, SITE)) as c:
        assert (await c.get("/api/audits/" + "0" * 32)).status_code == 404
        assert (await c.get("/api/audits/..%2F..%2Fetc%2Fpasswd")).status_code == 404


async def test_unexpected_error_does_not_leak_details(settings):
    app = create_app()

    class Exploding:
        llm_configured = False

        async def run(self, url):
            raise RuntimeError("secret internal detail")

    app.dependency_overrides[get_audit_service] = lambda: Exploding()
    async with api(app) as c:
        response = await c.post("/api/audits", json={"url": HOME})
    assert response.status_code == 500 and "secret" not in response.text
    assert response.json()["error"]["code"] == "internal_error"


async def test_page_and_depth_limits_are_reported_in_api(settings):
    import dataclasses
    routes = {HOME: html_page(links=[f"/p{i}" for i in range(6)])}
    routes.update({f"https://shop.example.com/p{i}": html_page() for i in range(6)})
    small = dataclasses.replace(settings, max_pages=3)
    async with api(build_app(small, routes)) as c:
        body = (await c.post("/api/audits", json={"url": HOME})).json()
    assert body["crawl"]["page_limit_reached"] and body["crawl"]["pages_attempted"] == 3
    assert any("Page limit" in text for text in body["limitations"])
