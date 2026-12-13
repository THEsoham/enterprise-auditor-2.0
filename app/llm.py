"""
All AI calls go to a local model server (Ollama by default) through its OpenAI-compatible
API. The `openai` package is used only as the client library: no request goes to OpenAI.

Settings (environment variables):
- LLM_BASE_URL       the model server, default http://127.0.0.1:11434/v1 (Ollama on this machine)
- LLM_API_KEY        sent as the bearer token, for a server behind a tunnel that checks one
- LLM_MODEL          the Auditor, which writes findings (default contract-auditor:
                     qwen3.5:4b with a 12K context, made by scripts/setup_local_models.py)
- LLM_VERIFIER_MODEL the Skeptic, deliberately a different model so a model never marks
                     its own work (default contract-skeptic: qwen2.5:3b, 12K context)
- LLM_EMBED_MODEL    embeddings for vector search (default nomic-embed-text)
- LLM_TIMEOUT        seconds to wait for one reply (default 300; local models are slow)
- LLM_PARALLEL       audit probes sent to the model at once (default 1: one laptop GPU)
"""

import os

from openai import OpenAI

DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"


def base_url() -> str:
    return os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")


def auditor_model() -> str:
    return os.getenv("LLM_MODEL", "contract-auditor")


def verifier_model() -> str:
    return os.getenv("LLM_VERIFIER_MODEL", "contract-skeptic")


def embedding_model() -> str:
    return os.getenv("LLM_EMBED_MODEL", "nomic-embed-text")


def parallel_requests() -> int:
    try:
        return max(1, int(os.getenv("LLM_PARALLEL", "1")))
    except ValueError:
        return 1


def client() -> OpenAI:
    return OpenAI(
        base_url=base_url(),
        # Ollama ignores the key, but the client library requires one
        api_key=os.getenv("LLM_API_KEY") or "local",
        timeout=float(os.getenv("LLM_TIMEOUT", "300")),
        max_retries=1,
    )


def chat_json(messages: list[dict], model: str | None = None) -> str | None:
    """One chat call that asks for a JSON object; returns the reply text."""
    response = client().chat.completions.create(
        model=model or auditor_model(),
        messages=messages,
        temperature=0,
        response_format={"type": "json_object"},
        # Thinking models (Qwen 3.x) otherwise spend thousands of tokens before answering
        # and can run out of room for the JSON; models without thinking ignore this
        reasoning_effort="none",
    )
    return response.choices[0].message.content


def server_status() -> dict:
    """Whether the model server answers and which of the configured models it has."""
    wanted = {auditor_model(), verifier_model(), embedding_model()}
    try:
        available = {m.id for m in client().with_options(timeout=5.0, max_retries=0).models.list()}
    except Exception as error:
        return {"reachable": False, "error": str(error)[:200], "missing_models": sorted(wanted)}

    def has(name: str) -> bool:
        return name in available or f"{name}:latest" in available

    return {"reachable": True, "missing_models": sorted(m for m in wanted if not has(m))}
