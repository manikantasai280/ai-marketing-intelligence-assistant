import pytest

from app.core import security
from app.core.errors import InvalidURLError, UnresolvableHostError, UnsafeURLError, UnsupportedSchemeError
from app.core.security import is_public_ip, validate_public_url
from app.crawler.fetcher import fetch
from conftest import make_client


@pytest.mark.parametrize("url", ["https://example.com", "http://example.com/path?x=1", "example.com", "https://8.8.8.8/"])
async def test_valid_urls_are_accepted(url):
    assert (await validate_public_url(url)).startswith("http")


@pytest.mark.parametrize("url", ["", "   ", "http://", "not a url", "https://exa mple.com"])
async def test_invalid_urls_are_rejected(url):
    with pytest.raises(InvalidURLError):
        await validate_public_url(url)


@pytest.mark.parametrize("url", ["ftp://example.com", "file:///etc/passwd", "javascript:alert(1)", "gopher://example.com"])
async def test_unsupported_schemes_are_rejected(url):
    with pytest.raises(UnsupportedSchemeError):
        await validate_public_url(url)


@pytest.mark.parametrize("url", [
    "http://localhost", "http://127.0.0.1", "http://10.0.0.5", "http://192.168.1.1", "http://172.16.0.1",
    "http://169.254.169.254/latest/meta-data", "http://[::1]/", "http://0.0.0.0", "http://[::ffff:127.0.0.1]/",
    "http://metadata.google.internal", "http://printer.local", "http://100.64.0.1", "http://user:pw@example.com",
])
async def test_ssrf_targets_are_blocked(url):
    with pytest.raises(UnsafeURLError):
        await validate_public_url(url)


async def test_hostname_resolving_to_private_ip_is_blocked(monkeypatch):
    async def private(host, port):
        return ["10.1.2.3"]
    monkeypatch.setattr(security, "resolve_ips", private)
    with pytest.raises(UnsafeURLError):
        await validate_public_url("https://innocent-looking.example")


async def test_mixed_public_and_private_dns_answers_are_blocked(monkeypatch):
    async def mixed(host, port):
        return ["93.184.216.34", "127.0.0.1"]
    monkeypatch.setattr(security, "resolve_ips", mixed)
    with pytest.raises(UnsafeURLError):
        await validate_public_url("https://example.com")


async def test_unresolvable_host_is_reported(monkeypatch):
    async def fail(host, port):
        raise UnresolvableHostError("nope")
    monkeypatch.setattr(security, "resolve_ips", fail)
    with pytest.raises(UnresolvableHostError):
        await validate_public_url("https://does-not-exist.example")


def test_is_public_ip():
    assert is_public_ip("8.8.8.8")
    assert not any(is_public_ip(ip) for ip in ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "224.0.0.1", "::ffff:10.0.0.1"])


async def test_redirect_to_private_address_is_blocked_before_request(settings):
    client = make_client({"https://example.com/": (302, {"location": "http://169.254.169.254/latest/meta-data"}, "")})
    result = await fetch(client, "https://example.com/", settings)
    assert result.error_kind == "blocked"
    assert all("169.254.169.254" not in url for _, url in client.requested)  # never even requested


async def test_redirect_to_file_scheme_is_blocked(settings):
    client = make_client({"https://example.com/": (302, {"location": "file:///etc/passwd"}, "")})
    assert (await fetch(client, "https://example.com/", settings)).error_kind == "blocked"
