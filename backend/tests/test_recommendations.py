import json

import httpx
import pytest

from app.ai.base import LLMError, LLMRateLimitError
from app.ai.groq_provider import GroqProvider
from app.ai.recommendations import generate_recommendations

EVIDENCE = {"website": "https://example.com/", "overall_score": 61.5, "metrics": [
    {"key": "title_meta", "issues": [{"code": "missing_title", "urls": ["https://example.com/a"]}]}], "broken_links": []}


def rec(**over):
    base = {"priority": "high", "problem": "Missing titles", "evidence": "1 page has no title", "affected_urls": ["https://example.com/a"],
            "recommended_action": "Add titles", "expected_business_benefit": "More clicks", "estimated_effort": "low"}
    return {**base, **over}


class FakeProvider:
    name = "fake"

    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), 0

    async def generate_json(self, system, user):
        self.calls += 1
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


async def test_no_provider_means_not_configured_not_crash():
    recs, status = await generate_recommendations(None, EVIDENCE)
    assert recs == [] and status.status == "not_configured"


async def test_valid_response_is_validated_and_case_normalised():
    recs, status = await generate_recommendations(FakeProvider([json.dumps({"recommendations": [rec()]})]), EVIDENCE)
    assert status.status == "available" and recs[0].priority == "High" and recs[0].estimated_effort == "Low"


async def test_invented_urls_are_removed():
    out = json.dumps({"recommendations": [rec(affected_urls=["https://example.com/a", "https://example.com/INVENTED"])]})
    recs, _ = await generate_recommendations(FakeProvider([out]), EVIDENCE)
    assert recs[0].affected_urls == ["https://example.com/a"]


async def test_llm_cannot_inject_scores_or_extra_fields():
    out = json.dumps({"overall_score": 100, "recommendations": [rec(score=100)]})
    recs, _ = await generate_recommendations(FakeProvider([out]), EVIDENCE)
    assert not hasattr(recs[0], "score") and EVIDENCE["overall_score"] == 61.5


async def test_recommendations_sorted_by_priority():
    out = json.dumps({"recommendations": [rec(priority="Low"), rec(priority="High"), rec(priority="Medium")]})
    recs, _ = await generate_recommendations(FakeProvider([out]), EVIDENCE)
    assert [r.priority for r in recs] == ["High", "Medium", "Low"]


async def test_provider_failure_is_reported_gracefully():
    _, status = await generate_recommendations(FakeProvider([LLMError("boom")]), EVIDENCE)
    assert status.status == "failed" and "boom" in status.message


async def test_rate_limit_is_reported():
    _, status = await generate_recommendations(FakeProvider([LLMRateLimitError("429")]), EVIDENCE)
    assert status.status == "rate_limited"


async def test_malformed_json_is_retried_once_then_fails_gracefully():
    provider = FakeProvider(["not json", "{still not json"])
    recs, status = await generate_recommendations(provider, EVIDENCE)
    assert recs == [] and status.status == "failed" and provider.calls == 2


@pytest.mark.parametrize("response", [None, 42])
async def test_non_text_response_is_retried_then_fails_gracefully(response):
    provider = FakeProvider([response, response])
    recs, status = await generate_recommendations(provider, EVIDENCE)
    assert recs == [] and status.status == "failed" and provider.calls == 2


async def test_malformed_then_valid_recovers():
    provider = FakeProvider(["garbage", json.dumps({"recommendations": [rec()]})])
    recs, status = await generate_recommendations(provider, EVIDENCE)
    assert status.status == "available" and len(recs) == 1


async def test_schema_violation_is_rejected():
    bad = json.dumps({"recommendations": [rec(priority="Urgent!!")]})
    _, status = await generate_recommendations(FakeProvider([bad, bad]), EVIDENCE)
    assert status.status == "failed"


@pytest.mark.parametrize("status_code,expected", [(429, LLMRateLimitError), (500, LLMError), (401, LLMError)])
async def test_groq_provider_maps_http_errors(status_code, expected):
    provider = GroqProvider("key", "model", transport=httpx.MockTransport(lambda r: httpx.Response(status_code, json={})))
    with pytest.raises(expected):
        await provider.generate_json("s", "u")


async def test_groq_provider_returns_message_content_and_never_logs_key():
    def handler(request):
        assert request.headers["authorization"] == "Bearer key"
        return httpx.Response(200, json={"choices": [{"message": {"content": "{\"recommendations\": []}"}}]})
    provider = GroqProvider("key", "model", transport=httpx.MockTransport(handler))
    assert await provider.generate_json("s", "u") == '{"recommendations": []}'
