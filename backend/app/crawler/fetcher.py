"""One safe HTTP fetch: SSRF check on every hop, manual redirects, size cap, clear errors."""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.core.config import Settings
from app.core.errors import AuditError, UnresolvableHostError
from app.core.security import validate_public_url

REDIRECT_STATUSES = {301, 302, 303, 307, 308}


@dataclass
class FetchResult:
    requested_url: str
    final_url: str
    status_code: int | None = None
    content_type: str | None = None
    text: str | None = None
    # error_kind: timeout | network | blocked | too_large | too_many_redirects
    error_kind: str | None = None
    error: str | None = None

    @property
    def is_html(self) -> bool:
        return self.content_type is None or "html" in self.content_type


def _is_textual(content_type: str | None) -> bool:
    return content_type is None or content_type.startswith("text/") or "xml" in content_type


async def _read_capped(response: httpx.Response, limit: int) -> bytes | None:
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


async def fetch(
    client: httpx.AsyncClient,
    url: str,
    settings: Settings,
    *,
    method: str = "GET",
    want_body: bool = True,
) -> FetchResult:
    """Fetch `url`. Never raises for network problems: errors are returned in the result.

    Redirects are followed manually (client.follow_redirects must be False) so that EVERY
    destination is validated against the SSRF rules before we request it.
    """
    current = url
    for _ in range(settings.max_redirects + 1):
        try:
            await validate_public_url(current)
        except UnresolvableHostError as exc:
            return FetchResult(url, current, error_kind="network", error=exc.message)
        except AuditError as exc:
            return FetchResult(url, current, error_kind="blocked", error=exc.message)

        try:
            async with client.stream(
                method,
                current,
                headers={"User-Agent": settings.user_agent},
                timeout=settings.request_timeout,
            ) as response:
                status = response.status_code
                location = response.headers.get("location")
                if status in REDIRECT_STATUSES and location:
                    current = urljoin(current, location)
                    continue

                content_type = (response.headers.get("content-type") or "").lower() or None
                text = None
                if want_body and status < 400 and _is_textual(content_type):
                    body = await _read_capped(response, settings.max_response_bytes)
                    if body is None:
                        return FetchResult(url, current, status, content_type, error_kind="too_large",
                                           error="Response exceeded the size limit.")
                    try:
                        text = body.decode(response.encoding or "utf-8", errors="replace")
                    except LookupError:  # unknown charset name in the header
                        text = body.decode("utf-8", errors="replace")
                return FetchResult(url, current, status, content_type, text)
        except httpx.TimeoutException:
            return FetchResult(url, current, error_kind="timeout",
                               error=f"Request timed out after {settings.request_timeout:g}s.")
        except httpx.HTTPError as exc:
            return FetchResult(url, current, error_kind="network", error=f"{type(exc).__name__}: {exc}")

    return FetchResult(url, current, error_kind="too_many_redirects",
                       error=f"More than {settings.max_redirects} redirects.")
