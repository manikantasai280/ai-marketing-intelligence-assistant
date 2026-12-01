"""Shared test helpers. No test touches the real network: HTTP is mocked with httpx.MockTransport
and DNS is replaced by a fake resolver."""
from __future__ import annotations

import httpx
import pytest

from app.core import security
from app.core.config import Settings

PUBLIC_IP = "93.184.216.34"


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    async def resolver(host: str, port: int) -> list[str]:
        return [PUBLIC_IP]

    monkeypatch.setattr(security, "resolve_ips", resolver)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(request_timeout=2.0, storage_dir=tmp_path / "audits")


def html_page(title: str = "A reasonably long page title for testing", links: list[str] | None = None,
              h1: str = "Main heading", description: str = "This is a meta description that is long enough to be within the recommended range for tests.",
              extra_head: str = "", body_extra: str = "") -> str:
    anchors = "".join(f'<a href="{href}">link</a>' for href in (links or []))
    return (f'<html><head><title>{title}</title><meta name="description" content="{description}">{extra_head}</head>'
            f'<body><main><h1>{h1}</h1><h2>Section heading here</h2><p>text</p>{anchors}{body_extra}</main></body></html>')


def make_client(routes: dict) -> httpx.AsyncClient:
    """Fake website. `routes` maps full URL -> html string | (status, headers, body) | Exception.
    Unknown URLs answer 404. The list of (method, url) requests is available as client.requested."""
    requested: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested.append((request.method, url))
        value = routes.get(url)
        if value is None:
            return httpx.Response(404, text="not found")
        if isinstance(value, Exception):
            raise value
        if isinstance(value, str):
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=value)
        status, headers, body = value
        return httpx.Response(status, headers=headers, text=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    client.requested = requested  # type: ignore[attr-defined]
    return client
