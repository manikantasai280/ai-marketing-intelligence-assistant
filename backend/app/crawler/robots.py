"""robots.txt handling (uses Python's standard-library parser)."""
from __future__ import annotations

from urllib.robotparser import RobotFileParser
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings
from app.crawler.fetcher import fetch


class RobotsPolicy:
    def __init__(self, parser: RobotFileParser | None, user_agent: str, note: str):
        self._parser = parser
        self._user_agent = user_agent
        self.note = note  # human-readable status, shown in the report

    def allowed(self, url: str, agent: str | None = None) -> bool:
        if self._parser is None:
            return True
        return self._parser.can_fetch(agent or self._user_agent, url)


async def load_robots(client: httpx.AsyncClient, start_url: str, settings: Settings) -> RobotsPolicy:
    """Fetch and parse /robots.txt of the start URL's origin.

    Following RFC 9309: a 4xx answer means 'unavailable' (crawling may proceed). A 5xx or
    network error means 'unreachable', so crawlers must assume complete disallow.
    """
    parts = urlsplit(start_url)
    result = await fetch(client, f"{parts.scheme}://{parts.netloc}/robots.txt", settings)
    ua = settings.user_agent
    if result.error_kind or (result.status_code or 0) >= 500:
        reason = result.error_kind or f"HTTP {result.status_code}"
        parser = RobotFileParser()
        parser.parse(["User-agent: *", "Disallow: /"])
        return RobotsPolicy(parser, ua, f"robots.txt could not be retrieved ({reason}); all paths disallowed.")
    if (result.status_code or 0) >= 400:
        return RobotsPolicy(None, ua, f"No robots.txt (HTTP {result.status_code}); all paths treated as allowed.")
    parser = RobotFileParser()
    parser.parse((result.text or "").splitlines())
    return RobotsPolicy(parser, ua, "robots.txt found and applied.")
