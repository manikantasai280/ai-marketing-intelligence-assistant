"""Central configuration, read from environment variables (and an optional .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[3]
USER_AGENT = "AIMarketingAuditBot/1.0 (+SEO audit tool; respects robots.txt)"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    max_pages: int = 30
    max_depth: int = 3
    concurrency: int = 5
    request_timeout: float = 10.0
    max_redirects: int = 5
    max_response_bytes: int = 2_000_000
    max_link_checks: int = 100  # cap on extra HTTP requests for links not crawled
    audit_timeout: float = 240.0
    user_agent: str = USER_AGENT
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"
    llm_timeout: float = 30.0
    storage_dir: Path = PROJECT_ROOT / "data" / "audits"


def get_settings() -> Settings:
    return Settings(
        max_pages=_env_int("MAX_PAGES", 30),
        max_depth=_env_int("MAX_DEPTH", 3),
        concurrency=max(1, _env_int("CONCURRENCY", 5)),
        max_link_checks=_env_int("MAX_LINK_CHECKS", 100),
        request_timeout=_env_float("REQUEST_TIMEOUT", 10.0),
        groq_api_key=os.getenv("GROQ_API_KEY") or None,
        groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        storage_dir=Path(os.getenv("AUDIT_STORAGE_DIR", PROJECT_ROOT / "data" / "audits")),
    )