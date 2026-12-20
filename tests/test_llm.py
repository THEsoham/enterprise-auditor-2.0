"""chat_json falls back to plain replies for models whose server cannot run JSON mode."""

from types import SimpleNamespace

import httpx
import pytest
from openai import BadRequestError

from app import llm


def _bad_request(message: str) -> BadRequestError:
    response = httpx.Response(400, request=httpx.Request("POST", "http://local/v1/chat/completions"))
    return BadRequestError(message, response=response, body=None)


class FakeCompletions:
    def __init__(self, error: Exception | None = None):
        self.error, self.calls = error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if "response_format" in kwargs and self.error:
            raise self.error
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": 1}'))], usage=None)


def _use(monkeypatch, completions):
    fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    monkeypatch.setattr(llm, "client", lambda: fake)
    monkeypatch.setattr(llm, "_NO_JSON_MODE", set())


def test_json_mode_is_used_when_the_server_supports_it(monkeypatch):
    completions = FakeCompletions()
    _use(monkeypatch, completions)
    assert llm.chat_json([{"role": "user", "content": "hi"}], model="m") == '{"ok": 1}'
    assert completions.calls[0]["response_format"] == {"type": "json_object"}


def test_a_model_without_json_mode_is_asked_without_it_from_then_on(monkeypatch):
    completions = FakeCompletions(_bad_request("Failed to initialize samplers: std::exception"))
    _use(monkeypatch, completions)
    assert llm.chat_json([{"role": "user", "content": "hi"}], model="phi") == '{"ok": 1}'
    assert llm.chat_json([{"role": "user", "content": "hi"}], model="phi") == '{"ok": 1}'
    # First call: JSON mode refused, then retried without; second call goes straight to plain
    assert ["response_format" in c for c in completions.calls] == [True, False, False]


def test_other_bad_requests_are_not_hidden(monkeypatch):
    _use(monkeypatch, FakeCompletions(_bad_request("model 'nope' not found")))
    with pytest.raises(BadRequestError):
        llm.chat_json([{"role": "user", "content": "hi"}], model="nope")
