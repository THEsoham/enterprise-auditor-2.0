"""
A small gateway that lets the app reach the models on this laptop from anywhere (for example
the copy deployed on Render), without exposing Ollama itself.

Ollama has no authentication, and its API can also download and delete models. This gateway:
  - requires "Authorization: Bearer <MODEL_GATEWAY_KEY>" on every request
  - passes on only what the app uses: /v1/chat/completions, /v1/embeddings and /v1/models
  - only lets requests use the models listed in GATEWAY_MODELS (default: the app's models)

    .venv/Scripts/python.exe scripts/model_gateway.py          # listens on 127.0.0.1:11500

scripts/serve_models.ps1 starts it together with a Cloudflare tunnel and prints the address and
key to set as LLM_BASE_URL and LLM_API_KEY where the app runs.
"""

import hmac
import json
import os
import sys
from pathlib import Path

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from app import llm  # noqa: E402

OLLAMA = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
KEY = os.getenv("MODEL_GATEWAY_KEY", "")
ALLOWED_PATHS = {"chat/completions", "embeddings", "models"}
MAX_BODY_BYTES = 2_000_000


def allowed_models() -> set[str]:
    configured = os.getenv("GATEWAY_MODELS", "")
    names = {m.strip() for m in configured.split(",") if m.strip()} or {
        llm.auditor_model(), llm.verifier_model(), llm.embedding_model(),
    }
    return names | {f"{n}:latest" for n in names if ":" not in n}


app = FastAPI(title="Enterprise Auditor model gateway", docs_url=None, redoc_url=None, openapi_url=None)
client = httpx.AsyncClient(timeout=httpx.Timeout(float(os.getenv("LLM_TIMEOUT", "300")), connect=10.0))


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"message": message}})


@app.get("/health")
async def health():
    """Unauthenticated liveness check: says only whether Ollama answers."""
    try:
        ok = (await client.get(f"{OLLAMA}/api/version", timeout=5.0)).status_code == 200
    except httpx.HTTPError:
        ok = False
    return {"gateway": "ok", "ollama": "ok" if ok else "unreachable"}


@app.api_route("/v1/{path:path}", methods=["GET", "POST"])
async def proxy(path: str, request: Request):
    supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not KEY or not hmac.compare_digest(supplied.encode(), KEY.encode()):
        return _error(401, "Missing or wrong API key.")
    if path not in ALLOWED_PATHS:
        return _error(404, "Not available through this gateway.")

    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        return _error(413, "Request too large.")
    stream = False
    if request.method == "POST":
        try:
            payload = json.loads(body or b"{}")
        except json.JSONDecodeError:
            return _error(400, "The body must be JSON.")
        if payload.get("model") not in allowed_models():
            return _error(403, f"Model {payload.get('model')!r} is not served here.")
        stream = bool(payload.get("stream"))

    upstream = client.build_request(
        request.method, f"{OLLAMA}/v1/{path}", content=body,
        headers={"content-type": request.headers.get("content-type", "application/json")},
    )
    try:
        response = await client.send(upstream, stream=True)
    except httpx.HTTPError as error:
        return _error(502, f"The model server is not answering: {error}")

    if path == "models" and response.status_code == 200:
        # List only the models this gateway serves
        data = json.loads(await response.aread())
        await response.aclose()
        names = allowed_models()
        data["data"] = [m for m in data.get("data", []) if m.get("id") in names]
        return JSONResponse(data)

    if stream:
        async def chunks():
            try:
                async for chunk in response.aiter_raw():
                    yield chunk
            finally:
                await response.aclose()
        return StreamingResponse(chunks(), status_code=response.status_code,
                                 media_type=response.headers.get("content-type"))
    content = await response.aread()
    await response.aclose()
    return Response(content, status_code=response.status_code, media_type=response.headers.get("content-type"))


def main() -> int:
    if not KEY or len(KEY) < 24:
        print("Set MODEL_GATEWAY_KEY (24+ random characters) in .env first; serve_models.ps1 makes one.")
        return 1
    uvicorn.run(app, host=os.getenv("GATEWAY_HOST", "127.0.0.1"), port=int(os.getenv("GATEWAY_PORT", "11500")),
                log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
