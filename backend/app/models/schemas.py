"""Pydantic models: the shape of the API request and response."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AuditRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048, description="Website URL to audit")


class Issue(BaseModel):
    """One finding inside a metric, with the pages it affects."""

    code: str
    description: str
    count: int
    urls: list[str] = Field(default_factory=list)  # capped list of examples


class MetricResult(BaseModel):
    key: str
    name: str
    status: Literal["evaluated", "not_evaluated"]
    score: float | None = Field(default=None, ge=0, le=100)
    passed: bool | None = None  # None = could not be determined
    summary: str
    pages_evaluated: int = 0
    issues: list[Issue] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class ScoreContribution(BaseModel):
    key: str
    name: str
    weight: float
    score: float | None
    points: float  # score * weight (0 if not evaluated)


class OverallScore(BaseModel):
    score: float | None
    grade: str
    complete: bool  # False if any metric could not be evaluated
    contributions: list[ScoreContribution]
    notes: list[str] = Field(default_factory=list)


class CrawlStats(BaseModel):
    pages_attempted: int
    pages_analyzed: int
    pages_failed: int
    pages_skipped: int
    max_pages: int
    max_depth: int
    page_limit_reached: bool
    depth_limit_reached: bool
    unique_internal_links: int
    links_checked_over_http: int
    duration_seconds: float
    robots_txt: str


class PageSummary(BaseModel):
    url: str
    depth: int
    status_code: int | None
    outcome: str
    error: str | None = None


class SkippedPage(BaseModel):
    url: str
    depth: int
    reason: str


class LinkIssue(BaseModel):
    source_page: str
    destination_url: str
    status: Literal["broken", "unverified"]
    http_status: int | None = None
    error: str | None = None


class Recommendation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    priority: Literal["High", "Medium", "Low"]
    problem: str = Field(min_length=1)
    evidence: str = Field(min_length=1)
    affected_urls: list[str] = Field(default_factory=list)
    recommended_action: str = Field(min_length=1)
    expected_business_benefit: str = Field(min_length=1)
    estimated_effort: Literal["Low", "Medium", "High"]

    @field_validator("priority", "estimated_effort", mode="before")
    @classmethod
    def _normalize_case(cls, value: Any) -> Any:
        return value.strip().capitalize() if isinstance(value, str) else value


class RecommendationSet(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recommendations: list[Recommendation] = Field(max_length=10)


class AIStatus(BaseModel):
    status: Literal["available", "not_configured", "rate_limited", "failed"]
    message: str
    provider: str | None = None


class AuditResponse(BaseModel):
    audit_id: str
    created_at: datetime
    starting_url: str
    status: Literal["completed"] = "completed"
    crawl: CrawlStats
    pages: list[PageSummary]
    skipped_pages: list[SkippedPage]
    limitations: list[str]
    metrics: list[MetricResult]
    score: OverallScore
    broken_links: list[LinkIssue]
    unverified_links: list[LinkIssue]
    ai_status: AIStatus
    ai_recommendations: list[Recommendation]
