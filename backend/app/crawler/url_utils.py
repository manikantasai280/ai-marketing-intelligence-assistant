"""URL normalization helpers.

Goal: two URLs that point to the same page get the same string (so we do not crawl twice),
while genuinely different pages stay different.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

DEFAULT_PORTS = {"http": 80, "https": 443}
TRACKING_PARAMS = {"gclid", "fbclid", "msclkid", "mc_cid", "mc_eid", "_ga", "yclid", "igshid"}
# Infrastructure paths injected by CDNs (e.g. Cloudflare "/cdn-cgi/l/email-protection"). They answer 404
# to bots by design, so reporting them as broken links would be a false positive.
IGNORED_PATH_PREFIXES = ("/cdn-cgi/",)
NON_HTML_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico", ".zip", ".gz", ".rar",
    ".mp3", ".mp4", ".mov", ".avi", ".css", ".js", ".json", ".xml", ".txt", ".csv", ".doc",
    ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".woff", ".woff2", ".ttf", ".eot",
}


def _is_tracking_param(name: str) -> bool:
    lowered = name.lower()
    return lowered.startswith("utm_") or lowered in TRACKING_PARAMS


def normalize_url(url: str, base: str | None = None) -> str | None:
    """Return a canonical absolute http(s) URL, or None if the link is not crawlable
    (mailto:, tel:, javascript:, malformed, ...).

    Policy:
      * relative URLs are resolved against `base`; fragments (#...) are removed
      * scheme and hostname are lower-cased; default ports (:80/:443) are dropped
      * path: empty path becomes "/", any other trailing slash is removed
        (assumption: /about and /about/ are the same page)
      * query: tracking parameters (utm_*, gclid, fbclid, ...) are removed, all other
        parameters are kept and sorted so that ?a=1&b=2 equals ?b=2&a=1
    """
    try:
        absolute = urljoin(base, url) if base else url
        parts = urlsplit(absolute)
        scheme = parts.scheme.lower()
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if scheme not in DEFAULT_PORTS or not host:
        return None

    host = host.lower().rstrip(".")
    if ":" in host:  # IPv6 literal needs brackets again
        host = f"[{host}]"
    netloc = host if port in (None, DEFAULT_PORTS[scheme]) else f"{host}:{port}"

    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"

    query_pairs = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking_param(k)]
    query = urlencode(sorted(query_pairs))
    return f"{scheme}://{netloc}{path}" + (f"?{query}" if query else "")


def hostname_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def looks_like_html_page(url: str) -> bool:
    """Cheap pre-filter: skip obvious files (pdf, images...) when choosing pages to crawl."""
    path = urlsplit(url).path.lower()
    last = path.rsplit("/", 1)[-1]
    dot = last.rfind(".")
    return dot == -1 or last[dot:] not in NON_HTML_EXTENSIONS


def extract_internal_links(soup: BeautifulSoup, page_url: str, host: str) -> list[str]:
    """All unique same-hostname links found in <a href>, normalized, in document order."""
    found: dict[str, None] = {}
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href:
            continue
        normalized = normalize_url(href, base=page_url)
        if normalized and hostname_of(normalized) == host and normalized != page_url \
                and not urlsplit(normalized).path.startswith(IGNORED_PATH_PREFIXES):
            found.setdefault(normalized)
    return list(found)