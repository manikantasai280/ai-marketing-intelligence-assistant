"""Shared helpers for the analyzers."""
from __future__ import annotations

from dataclasses import dataclass

from bs4 import BeautifulSoup

from app.models.schemas import Issue, MetricResult

MAX_EXAMPLE_URLS = 10
PASS_THRESHOLD = 80.0  # for the custom metrics: average page score >= 80 counts as "good"


@dataclass
class ParsedPage:
    url: str
    soup: BeautifulSoup


def clean_text(text: str | None) -> str:
    """Collapse all whitespace runs to single spaces."""
    return " ".join((text or "").split())


def make_issue(code: str, description: str, urls: list[str]) -> Issue | None:
    return Issue(code=code, description=description, count=len(urls), urls=urls[:MAX_EXAMPLE_URLS]) if urls else None


def not_evaluated(key: str, name: str, reason: str) -> MetricResult:
    return MetricResult(key=key, name=name, status="not_evaluated", score=None, passed=None, summary=reason)


def average(values: list[float]) -> float:
    return round(sum(values) / len(values), 1) if values else 0.0
