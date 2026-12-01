from app.models.schemas import MetricResult
from app.scoring.scorer import WEIGHTS, calculate_overall_score, grade_for


def metric(key: str, score: float | None) -> MetricResult:
    return MetricResult(key=key, name=key, status="evaluated" if score is not None else "not_evaluated",
                        score=score, summary="")


def all_metrics(**scores):
    return [metric(k, scores.get(k, 100.0)) for k in WEIGHTS]


def test_weights_sum_to_one():
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9


def test_overall_score_matches_assignment_formula():
    result = calculate_overall_score(all_metrics(title_meta=100, broken_links=50, headings=80, structured_data=60, ai_readiness=40))
    assert result.score == 64.5  # 20 + 12.5 + 12 + 12 + 8
    assert result.complete and result.grade == "C"


def test_scoring_is_deterministic():
    metrics = all_metrics(title_meta=71.3, broken_links=33, headings=90, structured_data=12.5, ai_readiness=55)
    assert calculate_overall_score(metrics) == calculate_overall_score(metrics)


def test_unevaluated_metric_gets_no_credit_and_marks_incomplete():
    result = calculate_overall_score(all_metrics(broken_links=None))
    assert result.score == 75.0 and result.complete is False  # 100 - 25 points
    assert any("could not be evaluated" in n for n in result.notes)


def test_zero_pages_gives_no_score_instead_of_crashing():
    result = calculate_overall_score([])
    assert result.score is None and result.grade == "N/A" and not result.complete


def test_grade_boundaries():
    assert [grade_for(s) for s in (95, 90, 75, 60, 40, 39.9)] == ["A", "A", "B", "C", "D", "F"]
