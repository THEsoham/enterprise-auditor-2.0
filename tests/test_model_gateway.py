import importlib
import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

KEY = "k" * 32


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.setenv("MODEL_GATEWAY_KEY", KEY)
    monkeypatch.setenv("GATEWAY_MODELS", "contract-auditor,contract-skeptic,nomic-embed-text")
    import model_gateway
    module = importlib.reload(model_gateway)
    calls = []

    def ollama(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [
                {"id": "contract-auditor:latest"}, {"id": "contract-skeptic:latest"}, {"id": "private-model:latest"},
            ]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    module.client = httpx.AsyncClient(transport=httpx.MockTransport(ollama))
    test_client = TestClient(module.app)
    test_client.calls = calls
    return test_client


def auth(key=KEY):
    return {"Authorization": f"Bearer {key}"}


def chat(model="contract-auditor"):
    return {"model": model, "messages": [{"role": "user", "content": "hi"}]}


def test_requests_without_the_key_are_refused(gateway):
    assert gateway.post("/v1/chat/completions", json=chat()).status_code == 401
    assert gateway.post("/v1/chat/completions", json=chat(), headers=auth("wrong")).status_code == 401
    assert gateway.calls == []


def test_a_chat_with_the_key_reaches_the_model_server(gateway):
    response = gateway.post("/v1/chat/completions", json=chat(), headers=auth())
    assert response.status_code == 200
    assert gateway.calls[0].url.path == "/v1/chat/completions"
    assert json.loads(gateway.calls[0].content)["model"] == "contract-auditor"


def test_only_the_apps_models_can_be_used(gateway):
    assert gateway.post("/v1/chat/completions", json=chat("someone-elses-model"), headers=auth()).status_code == 403
    assert gateway.calls == []


def test_ollamas_management_api_is_not_reachable(gateway):
    # Pulling or deleting models must never be possible from outside
    assert gateway.post("/v1/pull", json={"model": "x"}, headers=auth()).status_code == 404
    assert gateway.post("/api/delete", json={"model": "x"}, headers=auth()).status_code in (404, 405)
    assert gateway.calls == []


def test_the_model_list_shows_only_served_models(gateway):
    ids = [m["id"] for m in gateway.get("/v1/models", headers=auth()).json()["data"]]
    assert ids == ["contract-auditor:latest", "contract-skeptic:latest"]
