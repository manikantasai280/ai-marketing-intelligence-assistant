"""Deterministic overall score. Pure Python math: no network, no LLM, no randomness.

Overall = sum(metric_score * weight). Rules:
  * every metric score is 0..100
  * a metric that could not be evaluated contributes 0 points (never full marks) and the
    result is flagged complete=False
  * if NO metric could be evaluated (e.g. zero pages), the overall score is None
"""
from __future__ import annotations

from app.models.schemas import MetricResult, OverallScore, ScoreContribution

WEIGHTS: dict[str, float] = {
    "title_meta": 0.20,
    "broken_links": 0.25,
    "headings": 0.15,
    "structured_data": 0.20,
    "ai_readiness": 0.20,
}


def grade_for(score: float) -> str:
    for threshold, grade in ((90, "A"), (75, "B"), (60, "C"), (40, "D")):
        if score >= threshold:
            return grade
    return "F"


def calculate_overall_score(metrics: list[MetricResult]) -> OverallScore:
    by_key = {m.key: m for m in metrics}
    contributions: list[ScoreContribution] = []
    notes: list[str] = []
    total = 0.0

    for key, weight in WEIGHTS.items():
        metric = by_key.get(key)
        score = metric.score if metric and metric.status == "evaluated" else None
        points = (score or 0.0) * weight
        total += points
        contributions.append(ScoreContribution(key=key, name=metric.name if metric else key, weight=weight,
                                               score=score, points=round(points, 2)))
        if score is None:
            notes.append(f"'{metric.name if metric else key}' could not be evaluated and contributes 0 points.")

    evaluated = sum(1 for c in contributions if c.score is not None)
    if evaluated == 0:
        return OverallScore(score=None, grade="N/A", complete=False, contributions=contributions,
                            notes=["No metric could be evaluated, so no overall score is given."] + notes)
    overall = round(total, 1)
    return OverallScore(score=overall, grade=grade_for(overall), complete=evaluated == len(WEIGHTS),
                        contributions=contributions, notes=notes)
