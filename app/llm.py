"""
All AI calls go to a local model server (Ollama by default) through its OpenAI-compatible
API. The `openai` package is used only as the client library: no request goes to OpenAI.

Settings (environment variables):
- LLM_BASE_URL       the model server, default http://127.0.0.1:11434/v1 (Ollama on this machine)
- LLM_API_KEY        sent as the bearer token, for a server behind a tunnel that checks one
- LLM_MODEL          the Auditor, which writes findings (default contract-auditor:
                     Qwen3-4B fine-tuned, 12K context, made by scripts/setup_local_models.py)
- LLM_VERIFIER_MODEL the Skeptic, deliberately a different model so a model never marks
                     its own work (default contract-skeptic: Llama-3.2-3B fine-tuned, 8K context)
- LLM_EMBED_MODEL    embeddings for vector search (default nomic-embed-text)
- LLM_TIMEOUT        seconds to wait for one reply (default 300; local models are slow)
- LLM_PARALLEL       audit probes sent to the model at once (default 1: one laptop GPU)
"""

import os
import time

from openai import BadRequestError, OpenAI

from app import diagnostics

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


def estimate_tokens(text: str) -> int:
    """
    Rough token count, erring high. English is about 4 characters a token, but Hindi, Tamil or
    Chinese is close to one, and a prompt over the context window is cut off without an error.
    """
    plain = sum(1 for ch in text if ord(ch) < 0x250)
    return plain // 4 + (len(text) - plain) + 1


# Models whose server cannot run JSON mode. llama.cpp builds a grammar from the model's
# vocabulary to force valid JSON, and for some imported GGUF files (the fine-tuned Phi-3.5
# Skeptic) that fails with "Failed to initialize samplers". Those models are asked without
# JSON mode: the prompts ask for JSON, and replies are parsed leniently.
_NO_JSON_MODE: set[str] = set()


def chat_json(messages: list[dict], model: str | None = None) -> str | None:
    """One chat call that asks for a JSON object; returns the reply text."""
    name = model or auditor_model()
    request = dict(
        model=name,
        messages=messages,
        temperature=0,
        # Thinking models (Qwen 3.x) otherwise spend thousands of tokens before answering
        # and can run out of room for the JSON; models without thinking ignore this
        reasoning_effort="none",
    )
    start = time.perf_counter()
    response = None
    if name not in _NO_JSON_MODE:
        try:
            response = client().chat.completions.create(**request, response_format={"type": "json_object"})
        except BadRequestError as error:
            if "sampler" not in str(error).lower() and "grammar" not in str(error).lower():
                raise
            _NO_JSON_MODE.add(name)
    if response is None:
        response = client().chat.completions.create(**request)
    _record_call(name, start, response)
    return response.choices[0].message.content


def _record_call(model: str, start: float, response) -> None:
    """Measurement only: who called which model, how long it took and how many tokens it used."""
    usage = getattr(response, "usage", None)
    diagnostics.record(
        "llm_call",
        model=model,
        purpose=diagnostics.current_purpose(),
        seconds=round(time.perf_counter() - start, 3),
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
    )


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
