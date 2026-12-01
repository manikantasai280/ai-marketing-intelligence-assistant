"""SSRF protection.

The user gives us a URL and our server fetches it, so we must make sure the request can
never reach internal services (localhost, private networks, cloud metadata, ...).

What this module does:
  * only http/https schemes are allowed
  * credentials in the URL are rejected
  * well-known internal hostnames are rejected
  * the hostname is RESOLVED and EVERY resulting IP must be a public (global) address
  * the fetcher calls `validate_public_url` again for EVERY redirect hop

Known residual risk (documented in README): DNS rebinding. We validate the DNS answer and
then httpx resolves the name again when connecting. An attacker-controlled DNS server could
answer differently the second time. Full protection needs connecting to the validated IP.
"""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from urllib.parse import urlsplit

from app.core.errors import (
    InvalidURLError,
    UnresolvableHostError,
    UnsafeURLError,
    UnsupportedSchemeError,
)

ALLOWED_SCHEMES = {"http", "https"}
BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal", "metadata"}
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa")
_BARE_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+(:\d+)?([/?#].*)?$")


async def resolve_ips(host: str, port: int) -> list[str]:
    """Resolve a hostname to all of its IP addresses (A and AAAA)."""
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise UnresolvableHostError(f"Could not resolve host '{host}'.") from exc
    return sorted({info[4][0] for info in infos})


def is_public_ip(ip_text: str) -> bool:
    """True only for globally routable unicast addresses."""
    ip = ipaddress.ip_address(ip_text.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 must be judged as 127.0.0.1
    # is_global is False for private, loopback, link-local (169.254.x.x, incl. cloud
    # metadata), reserved, unspecified and carrier-grade NAT ranges.
    return ip.is_global and not ip.is_multicast


def prepare_user_url(raw: str) -> str:
    """Clean user input. 'example.com' becomes 'https://example.com' (assumption: marketers
    often omit the scheme). Anything else with a non-http scheme is rejected later."""
    value = (raw or "").strip()
    if not value:
        raise InvalidURLError("URL is empty.")
    if len(value) > 2048:
        raise InvalidURLError("URL is too long.")
    if any(ch.isspace() for ch in value):
        raise InvalidURLError("URL must not contain whitespace.")
    if "://" not in value and _BARE_HOST_RE.match(value):
        value = "https://" + value
    return value


async def validate_public_url(raw: str) -> str:
    """Return the cleaned URL if it is safe to fetch, otherwise raise an AuditError."""
    value = prepare_user_url(raw)
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        raise InvalidURLError("URL is malformed.") from exc

    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UnsupportedSchemeError(f"Scheme '{scheme or '(none)'}' is not allowed. Use http or https.")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise InvalidURLError("URL has no hostname.")
    if parts.username or parts.password:
        raise UnsafeURLError("URLs with embedded credentials are not allowed.")
    if host in BLOCKED_HOSTNAMES or host.endswith(BLOCKED_SUFFIXES):
        raise UnsafeURLError("This hostname refers to an internal address and is not allowed.")

    try:
        ips = [str(ipaddress.ip_address(host))]  # host is already an IP literal
    except ValueError:
        ips = await resolve_ips(host, port or (443 if scheme == "https" else 80))
    if not ips:
        raise UnresolvableHostError(f"Could not resolve host '{host}'.")
    # ALL answers must be public: one private record is enough to reject.
    if not all(is_public_ip(ip) for ip in ips):
        raise UnsafeURLError("This host resolves to a non-public network address and is not allowed.")
    return value
