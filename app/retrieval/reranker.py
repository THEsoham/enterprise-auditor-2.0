"""
Reranking: after hybrid search has collected ~20 candidate chunks, a reranker reads the
question and each chunk together and reorders them by how well the chunk answers it.
This is more accurate than embeddings or BM25 alone, which score the two separately.

Backends, chosen by the RERANKER environment variable:
- "cohere": Cohere Rerank API (needs COHERE_API_KEY)
- "local":  a cross-encoder running on the CPU via the optional `fastembed` package
- "llm":    the OpenAI chat model scores each chunk (needs OPENAI_API_KEY)
- "none":   keep the hybrid-search order
- "auto" (default): cohere if COHERE_API_KEY is set, else local if fastembed is
  installed, else llm if OPENAI_API_KEY is set, else none

Any failure falls back to the original order, so reranking can never break a search.
"""

import json
import os

import httpx

COHERE_URL = "https://api.cohere.com/v2/rerank"
COHERE_MODEL = "rerank-v3.5"
LOCAL_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
# Characters of each chunk the LLM reranker reads; enough to judge relevance
LLM_CHUNK_CHARS = 1200


def _fastembed_available() -> bool:
    try:
        import fastembed  # noqa: F401
    except ImportError:
        return False
    return True


def choose_backend() -> str:
    backend = os.getenv("RERANKER", "auto").strip().lower()
    if backend != "auto":
        return backend
    if os.getenv("COHERE_API_KEY"):
        return "cohere"
    if _fastembed_available():
        return "local"
    if os.getenv("OPENAI_API_KEY"):
        return "llm"
    return "none"


class Reranker:
    _local_model = None  # loaded once per process

    def __init__(self, backend: str | None = None):
        self.backend = backend or choose_backend()

    def rerank(self, query: str, chunks: list[dict], top_n: int | None = None) -> list[dict]:
        """The chunks reordered best-first, each with a "rerank_score". Never raises."""
        if len(chunks) < 2 or self.backend == "none":
            return chunks[:top_n] if top_n else chunks
        try:
            scores = getattr(self, f"_scores_{self.backend}")(query, [c.get("text", "") for c in chunks])
        except Exception as error:
            print(f"  [WARN] Reranking skipped ({self.backend}): {error}")
            return chunks[:top_n] if top_n else chunks

        ranked = sorted(
            zip(chunks, scores),
            # Ties keep the hybrid-search order
            key=lambda pair: (-pair[1], chunks.index(pair[0])),
        )
        result = [{**chunk, "rerank_score": round(float(score), 4)} for chunk, score in ranked]
        return result[:top_n] if top_n else result

    def _scores_cohere(self, query: str, texts: list[str]) -> list[float]:
        response = httpx.post(
            COHERE_URL,
            headers={"Authorization": f"Bearer {os.environ['COHERE_API_KEY']}"},
            json={"model": os.getenv("COHERE_RERANK_MODEL", COHERE_MODEL), "query": query, "documents": texts},
            timeout=20.0,
        )
        response.raise_for_status()
        scores = [0.0] * len(texts)
        for item in response.json()["results"]:
            scores[item["index"]] = item["relevance_score"]
        return scores

    def _scores_local(self, query: str, texts: list[str]) -> list[float]:
        if Reranker._local_model is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            Reranker._local_model = TextCrossEncoder(model_name=os.getenv("LOCAL_RERANK_MODEL", LOCAL_MODEL))
        return list(Reranker._local_model.rerank(query, texts))

    def _scores_llm(self, query: str, texts: list[str]) -> list[float]:
        from openai import OpenAI

        passages = "\n\n".join(f"[{i}]\n{text[:LLM_CHUNK_CHARS]}" for i, text in enumerate(texts))
        response = OpenAI().chat.completions.create(
            model=os.getenv("OPENAI_RERANK_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o-mini")),
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You rank contract passages by how directly they help answer a question. "
                        "Return only JSON."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Question:\n{query}\n\nPassages:\n{passages}\n\n"
                        "Score every passage from 0 (irrelevant) to 10 (directly answers the question, "
                        "including its conditions and exceptions). "
                        'Return {"scores": [{"index": 0, "score": 7}, ...]} with one entry per passage.'
                    ),
                },
            ],
            temperature=0,
            response_format={"type": "json_object"},
            timeout=20.0,
        )
        data = json.loads(response.choices[0].message.content)
        scores = [0.0] * len(texts)
        for item in data.get("scores", []):
            index = int(item.get("index", -1))
            if 0 <= index < len(texts):
                scores[index] = float(item.get("score", 0))
        return scores
