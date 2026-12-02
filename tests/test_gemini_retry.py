"""Gemini rate limits: wait and retry on a per-minute limit; skip a model whose daily quota is used up."""
import time

import pytest

from app.verification import verifier as v

DAILY = (
    "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota. "
    "* Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, "
    "limit: 20, model: gemini-3.6-flash, description: Generate content requests per day limit exceeded on "
    "Free Tier.\\nPlease retry in 20h27m59.937083779s.', 'status': 'RESOURCE_EXHAUSTED', 'details': "
    "[{'@type': 'type.googleapis.com/google.rpc.QuotaFailure', 'violations': [{'quotaId': "
    "'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]}, {'@type': "
    "'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '73679s'}]}}"
)
PER_MINUTE = (
    "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'Please retry in 3.2s.', 'details': "
    "[{'violations': [{'quotaId': 'GenerateRequestsPerMinutePerProjectPerModel-FreeTier'}]}, "
    "{'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '3s'}]}}"
)


class FakeError(Exception):
    def __init__(self, text, code=429):
        super().__init__(text)
        self.code = code


class FakeResponse:
    text = '{"verdict": "ACCEPTED"}'


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse()


@pytest.fixture
def make_verifier(monkeypatch):
    sleeps = []
    monkeypatch.setattr(v.time, "sleep", sleeps.append)
    monkeypatch.setattr(v.GeminiVerifier, "_cooldown_until", {})

    def build(outcomes, models=("m-main", "m-lite")):
        verifier = v.GeminiVerifier.__new__(v.GeminiVerifier)
        verifier.models = list(models)
        verifier.client = type("Client", (), {})()
        verifier.client.models = FakeModels(outcomes)
        return verifier, sleeps

    return build


def test_error_kinds_are_read_from_geminis_own_message():
    assert v.gemini_error_kind(FakeError(DAILY)) == ("daily", 73679.0)
    assert v.gemini_error_kind(FakeError(PER_MINUTE)) == ("per_minute", 3.0)
    assert v.gemini_error_kind(FakeError("503 UNAVAILABLE overloaded", code=503)) == ("other", None)
    # No RetryInfo block: the wait comes from "Please retry in ..."
    assert v.gemini_error_kind(FakeError("429 RESOURCE_EXHAUSTED per day. Please retry in 1h2m3s.")) == ("daily", 3723.0)


def test_a_per_minute_limit_waits_and_retries_the_same_model(make_verifier):
    verifier, sleeps = make_verifier([FakeError(PER_MINUTE), "ok"])
    text, used = verifier._gemini_verify("prompt")
    assert used == "gemini:m-main"
    assert verifier.client.models.calls == ["m-main", "m-main"]
    assert sleeps == [3.5]
    assert "m-main" not in v.GeminiVerifier._cooldown_until


def test_a_used_up_daily_quota_skips_the_model_until_it_resets(make_verifier):
    verifier, sleeps = make_verifier([FakeError(DAILY), "ok"])
    text, used = verifier._gemini_verify("prompt")
    assert used == "gemini:m-lite"
    assert sleeps == []  # no point waiting 20 hours
    skipped_for = v.GeminiVerifier._cooldown_until["m-main"] - time.time()
    assert skipped_for > 5 * 3600  # capped at MAX_DAILY_COOLDOWN (6 h)

    # The next finding goes straight to the lite model
    verifier.client.models.outcomes = ["ok"]
    verifier.client.models.calls.clear()
    assert verifier._gemini_verify("prompt")[1] == "gemini:m-lite"
    assert verifier.client.models.calls == ["m-lite"]


def test_a_rate_limit_that_persists_moves_on_after_the_retries(make_verifier):
    verifier, sleeps = make_verifier([FakeError(PER_MINUTE)] * 3 + ["ok"])
    assert verifier._gemini_verify("prompt")[1] == "gemini:m-lite"
    assert len(sleeps) == v.GeminiVerifier.RATE_LIMIT_RETRIES
    # A short skip only, so the model is tried again within the audit
    assert v.GeminiVerifier._cooldown_until["m-main"] - time.time() <= v.GeminiVerifier.COOLDOWN_SECONDS
