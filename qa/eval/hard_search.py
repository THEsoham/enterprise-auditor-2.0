"""
Which parts of the search earn their place? Runs 25 everyday questions ("Can they walk away with
hardly any warning?") against the trap contract and scores each stage on its own.

    .venv/Scripts/python.exe qa/eval/hard_search.py                      # all but the LLM reranker
    .venv/Scripts/python.exe qa/eval/hard_search.py --llm-reranker 10    # and that one, on 10 questions

The questions share few words with the clauses, and Schedule C repeats the contract's words
without answering anything, so this is much harder than the probes in run_eval.py --retrieval.
R@k: share of questions with a right section in the first k results. MRR: mean of 1 / its rank.
"""
import argparse
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "qa")]

import chromadb  # noqa: E402
from make_break_contract import QUESTIONS, build  # noqa: E402

from app.auditing.audit_planner import AuditPlanner  # noqa: E402
from app.chunking.semantic_chunker import chunk_pages, search_text  # noqa: E402
from app.ingestion.pdf_loader import load_pdf  # noqa: E402
from app.retrieval.contextualizer import add_context  # noqa: E402
from app.retrieval.reranker import Reranker, _fastembed_available, fuse_with_vector_rank  # noqa: E402
from app.retrieval.retriever import Retriever, section_key  # noqa: E402


def score(name: str, ranked: list[list[dict]], seconds: float, questions=QUESTIONS) -> None:
    ranks = []
    for (_, gold), results in zip(questions, ranked):
        keys = [(section_key((r.get("metadata") or {}).get("section", "")) or ("", ""))[1] for r in results]
        ranks.append(next((i for i, k in enumerate(keys, 1) if k in gold), None))
    n = len(ranks)
    at = {k: sum(1 for r in ranks if r and r <= k) / n for k in (1, 3, 5)}
    mrr = sum(1 / r for r in ranks if r) / n
    print(f"{name:40} R@1 {at[1]:.2f}  R@3 {at[3]:.2f}  R@5 {at[5]:.2f}  MRR {mrr:.3f}  "
          f"{1000 * seconds / n:6.0f} ms/question", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm-reranker", type=int, default=0, metavar="N", help="also time the LLM reranker on N questions")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        chunks = [c.model_dump() for c in chunk_pages(load_pdf(build(Path(tmp) / "trap.pdf")))]
    add_context(chunks, parties=AuditPlanner().extract_parties(chunks))
    print(f"{len(chunks)} chunks, {len(QUESTIONS)} questions\n")

    retriever = Retriever()
    retriever.index_chunks(chunks)
    texts = [q for q, _ in QUESTIONS]

    def timed(work) -> tuple[list, float]:
        started = time.perf_counter()
        return [work(q) for q in texts], time.perf_counter() - started

    ranked, seconds = timed(lambda q: retriever.bm25_search(q, 20))
    score("BM25 only", ranked, seconds)

    # The app's own index is left alone: this one lives in memory
    retriever.vector_store.collection = chromadb.EphemeralClient().get_or_create_collection("hard-search")
    vectors = retriever.embedding_service.embed_batch([search_text(c) for c in chunks])
    retriever.vector_store.add_chunks(chunks, vectors)
    ranked, seconds = timed(lambda q: retriever.vector_search(q, 20))
    score("Embeddings only", ranked, seconds)
    fused, seconds = timed(lambda q: retriever._fused_search([q], n_candidates=20, rrf_k=60))
    score("Hybrid (BM25 + embeddings, RRF)", fused, seconds)

    if _fastembed_available():
        reranker = Reranker("local")
        reranker.rerank("warm up", chunks[:2])
        started = time.perf_counter()
        ranked = [reranker.rerank(q, c) for q, c in zip(texts, fused)]
        seconds = time.perf_counter() - started
        score("Hybrid + cross-encoder", ranked, seconds)
        score("  + embedding rank (what the app does)", [fuse_with_vector_rank(r) for r in ranked], seconds)
        few = QUESTIONS[: args.llm_reranker or 10]
        score(f"  the same, first {len(few)} questions", [fuse_with_vector_rank(r) for r in ranked[: len(few)]],
              seconds * len(few) / len(QUESTIONS), few)
    if args.llm_reranker:
        few = QUESTIONS[: args.llm_reranker]
        score(f"Hybrid, first {len(few)} questions", fused[: len(few)], 0, few)
        reranker = Reranker("llm")
        started = time.perf_counter()
        ranked = [reranker.rerank(q, c) for (q, _), c in zip(few, fused)]
        seconds = time.perf_counter() - started
        score(f"Hybrid + LLM reranker, first {len(few)}", ranked, seconds, few)
        score("  + embedding rank", [fuse_with_vector_rank(r) for r in ranked], seconds, few)


if __name__ == "__main__":
    main()
