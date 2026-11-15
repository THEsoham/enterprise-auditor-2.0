"""
Contextual chunks: a chunk such as "The cap does not apply to fraud." means little on its
own. Before indexing, each chunk gets a short context line that is embedded and
keyword-indexed with it (never shown as contract text, never used for quote checks):

- always: the document title and the parties, e.g.
  "From: MASTER SERVICES AGREEMENT between Northstar Analytics and Meridian Cloud."
- with CONTEXTUAL_CHUNKS=llm: one AI-written sentence per chunk saying what it covers,
  e.g. "Exceptions to the limitation of liability for fraud and data breaches."
  This costs one small OpenAI call per ~20 chunks when a contract is indexed.
"""

import json
import os

LLM_BATCH = 20
LLM_CHUNK_CHARS = 1500
MAX_TITLE_CHARS = 80


def document_title(chunks: list[dict]) -> str:
    """The contract's first line, when it reads like a title."""
    for chunk in chunks[:1]:
        for line in chunk.get("text", "").splitlines():
            line = line.strip()
            if line:
                return line[:MAX_TITLE_CHARS] if len(line) <= MAX_TITLE_CHARS else ""
    return ""


def document_context(chunks: list[dict], parties: dict | None = None) -> str:
    title = document_title(chunks)
    parties = parties or {}
    names = [
        parties.get(key) for key in ("customer", "provider")
        if parties.get(key) and parties.get(key) not in ("Customer", "Provider")
    ]
    between = f" between {' and '.join(names)}" if len(names) == 2 else ""
    if not title and not between:
        return ""
    return f"From: {title or 'the agreement'}{between}".rstrip(".") + "."


def add_context(chunks: list[dict], parties: dict | None = None) -> None:
    """Store the context line (and, if enabled, an AI summary) in each chunk's metadata."""
    context = document_context(chunks, parties)
    for chunk in chunks:
        chunk.setdefault("metadata", {})["context"] = context

    if os.getenv("CONTEXTUAL_CHUNKS", "").strip().lower() == "llm" and os.getenv("OPENAI_API_KEY"):
        try:
            for start in range(0, len(chunks), LLM_BATCH):
                batch = chunks[start:start + LLM_BATCH]
                for chunk, summary in zip(batch, _summaries(batch, context)):
                    if summary:
                        chunk["metadata"]["summary"] = summary
        except Exception as error:
            print(f"  [WARN] Chunk summaries skipped: {error}")


def _summaries(chunks: list[dict], context: str) -> list[str]:
    from openai import OpenAI

    passages = "\n\n".join(
        f"[{i}] Section: {c.get('section') or ''}\n{c.get('text', '')[:LLM_CHUNK_CHARS]}"
        for i, c in enumerate(chunks)
    )
    response = OpenAI().chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        messages=[
            {"role": "system", "content": "You label contract passages for search. Return only JSON."},
            {
                "role": "user",
                "content": (
                    f"{context}\n\nFor each passage, write one short sentence (max 20 words) saying what "
                    "it covers, naming the topic in plain contract terms (e.g. 'Provider's right to "
                    "terminate for convenience on 30 days notice').\n\n"
                    f"{passages}\n\n"
                    'Return {"summaries": [{"index": 0, "summary": "..."}, ...]}.'
                ),
            },
        ],
        temperature=0,
        response_format={"type": "json_object"},
        timeout=30.0,
    )
    data = json.loads(response.choices[0].message.content)
    summaries = [""] * len(chunks)
    for item in data.get("summaries", []):
        index = int(item.get("index", -1))
        if 0 <= index < len(chunks):
            summaries[index] = str(item.get("summary", "")).strip()
    return summaries
