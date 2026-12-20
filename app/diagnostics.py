"""
Measurement only: a trace of what happened inside one audit, for qa/eval/run_eval.py.

Pipeline code calls record(...) at interesting points (what retrieval returned, and later
timings, token counts and verdicts). Nothing is recorded unless an audit has called
start_trace(), so debates, tests and the web app's other paths are unaffected, and
recording never changes what the pipeline does.

The trace is saved in the audit report under "diagnostics" (see AuditPipeline.audit).
"""

import contextlib
import os
import platform
import subprocess
import threading
import time
from importlib import metadata
from pathlib import Path

_lock = threading.Lock()
_active: "Trace | None" = None
# Which audit probe the current thread is working on (probes may run in worker threads)
_local = threading.local()


class Trace:
    def __init__(self):
        self.started = time.perf_counter()
        self.events: list[dict] = []

    def add(self, kind: str, data: dict) -> None:
        event = {"kind": kind, "probe": getattr(_local, "probe", None),
                 "t": round(time.perf_counter() - self.started, 3), **data}
        with _lock:
            self.events.append(event)

    def of_kind(self, kind: str) -> list[dict]:
        return [e for e in self.events if e["kind"] == kind]


def start_trace() -> Trace:
    global _active
    _active = Trace()
    return _active


def stop_trace() -> "Trace | None":
    global _active
    trace, _active = _active, None
    return trace


def active() -> bool:
    return _active is not None


@contextlib.contextmanager
def timed(stage: str, **data):
    """Record how long the enclosed block took, as a "stage" event."""
    start = time.perf_counter()
    try:
        yield
    finally:
        record("stage", stage=stage, seconds=round(time.perf_counter() - start, 3), **data)


@contextlib.contextmanager
def purpose(label: str):
    """Say who the model calls in this block are for ("auditor", "skeptic", "rerank"...)."""
    previous = getattr(_local, "purpose", None)
    _local.purpose = label
    try:
        yield
    finally:
        _local.purpose = previous


def current_purpose() -> str:
    return getattr(_local, "purpose", None) or "other"


def set_probe(probe_id: str | None) -> None:
    """Tag what this thread records next with the probe it belongs to."""
    _local.probe = probe_id


def record(kind: str, **data) -> None:
    """Add an event to the running audit's trace; does nothing when no trace is running."""
    trace = _active
    if trace is not None:
        trace.add(kind, data)


def events() -> list[dict]:
    """The running audit's events so far (empty when no trace is running)."""
    trace = _active
    return list(trace.events) if trace is not None else []


def live_events() -> list[dict]:
    """The running trace's own event list (it keeps growing until the trace stops)."""
    trace = _active
    return trace.events if trace is not None else []


def chunk_ref(chunk: dict) -> dict:
    """The few fields of a chunk worth keeping in a trace: its ID and section."""
    return {"id": chunk.get("chunk_id", ""), "section": (chunk.get("metadata") or {}).get("section") or ""}


# Settings that change what an audit produces, recorded with every run
SETTINGS = [
    "LLM_MODEL", "LLM_VERIFIER_MODEL", "LLM_EMBED_MODEL", "LLM_RERANK_MODEL",
    "LLM_PARALLEL", "LLM_TIMEOUT", "RERANKER", "FULL_CONTEXT_MAX_TOKENS", "CONTEXTUAL_CHUNKS",
    "UPLOAD_MAX_PROBES", "MAX_DEBATE_ROUNDS", "CHROMA_PERSIST_DIRECTORY",
]
PACKAGES = ["openai", "chromadb", "langgraph", "pymupdf", "pdfplumber", "fastapi"]


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], capture_output=True, text=True, timeout=5,
                             cwd=Path(__file__).resolve().parents[1])
        return out.stdout.strip() if out.returncode == 0 else None
    except Exception:
        return None


def _model_digests(names: list[str]) -> dict:
    """Ollama's digest for each model: it changes whenever the model's weights or settings change."""
    try:
        import httpx

        from app import llm
        root = llm.base_url().removesuffix("/v1")
        tags = httpx.get(f"{root}/api/tags", timeout=5.0).json().get("models", [])
    except Exception:
        return {}
    found = {}
    for name in names:
        for model in tags:
            if model.get("name") in (name, f"{name}:latest"):
                found[name] = {"digest": (model.get("digest") or "")[:12], "modified": model.get("modified_at", "")[:19],
                               "size_gb": round((model.get("size") or 0) / 1e9, 2),
                               "quantization": (model.get("details") or {}).get("quantization_level", "")}
    return found


def run_info(pipeline_version: str) -> dict:
    """Which code, settings and model versions produced an audit."""
    from app import llm
    from app.retrieval.reranker import choose_backend

    models = {"auditor": llm.auditor_model(), "skeptic": llm.verifier_model(), "embeddings": llm.embedding_model()}
    packages = {}
    for name in PACKAGES:
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pass
    status = _git("status", "--porcelain")
    return {
        "pipeline_version": pipeline_version,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "git_commit": _git("rev-parse", "--short", "HEAD"),
        "git_dirty": bool(status) if status is not None else None,
        "settings": {k: os.getenv(k) for k in SETTINGS if os.getenv(k) is not None},
        # Not the address itself: reports can reach a browser
        "llm_server": "local" if any(h in llm.base_url() for h in ("127.0.0.1", "localhost")) else "remote",
        "reranker_backend": choose_backend(),
        "models": models,
        "model_versions": _model_digests(list(models.values())),
        "python": platform.python_version(),
        "packages": packages,
    }
