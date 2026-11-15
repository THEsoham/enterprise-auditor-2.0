import re

from dotenv import load_dotenv

from app.retrieval.bm25 import BM25Index
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.vector_store import VectorStore

load_dotenv()

# Everyday wording mapped to the words contracts actually use, for the keyword search
QUERY_SYNONYMS = {
    "walk away": "terminate convenience",
    "get out of": "terminate convenience",
    "pull out": "terminate convenience",
    "cancel": "terminate",
    "exit": "terminate",
    "quit": "terminate",
    "keep our data": "retain customer data",
    "sued": "indemnify claim",
    "pay us": "liability damages",
    "logo": "publicity marketing",
}


# How much extra context a search may add on top of its best matches
MAX_NEIGHBOURS = 2
MAX_CROSS_REFERENCES = 3

ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}

# "Section 12.3", "Clause 8", "Article IV", "§ 5"
NUMBERED_REFERENCE = re.compile(
    r"(?:\b(?i:sections?|clauses?|articles?)|§)\s*(\d{1,2}|[IVXLC]{1,7}\b)(?:\.\d+)*"
)
# "Schedule B", "Annexure 2", "Exhibit A"
ANNEX_REFERENCE = re.compile(
    r"\b(?i:schedules?|annexures?|annex|appendix|appendices|exhibits?|attachments?)\s+([A-Z]|\d{1,2}|[IVX]{1,5})\b"
)
NUMBERED_SECTION = re.compile(r"^(?:(?i:article|section|clause)\s+)?(\d{1,2}|[IVXLC]{1,7})\b")
ANNEX_SECTION = re.compile(
    r"^(?i:schedule|annexure|annex|appendix|exhibit|attachment)(?:\s+([A-Z]|\d{1,2}|[IVX]{1,5}))?\b"
)


def _number(token: str) -> int | None:
    """12 -> 12, "IV" -> 4."""
    if token.isdigit():
        return int(token)
    if not token or any(ch not in ROMAN for ch in token):
        return None
    total = 0
    for ch, nxt in zip(token, token[1:] + " "):
        value = ROMAN[ch]
        total += -value if nxt in ROMAN and ROMAN[nxt] > value else value
    return total


def section_key(section: str) -> tuple[str, str] | None:
    """("num", "12") for "12. TERMINATION" or "ARTICLE XII", ("annex", "B") for "SCHEDULE B"."""
    section = (section or "").strip()
    annex = ANNEX_SECTION.match(section)
    if annex:
        return ("annex", (annex.group(1) or "").upper())
    numbered = NUMBERED_SECTION.match(section)
    if numbered and (numbered.group(1).isdigit() or section[:1].isalpha()):
        value = _number(numbered.group(1))
        return ("num", str(value)) if value else None
    return None


def referenced_keys(text: str) -> list[tuple[str, str]]:
    """Section keys the text refers to, in the order they appear."""
    found = []
    for match in NUMBERED_REFERENCE.finditer(text):
        value = _number(match.group(1))
        if value:
            found.append((match.start(), ("num", str(value))))
    for match in ANNEX_REFERENCE.finditer(text):
        found.append((match.start(), ("annex", match.group(1).upper())))
    keys = []
    for _, key in sorted(found):
        if key not in keys:
            keys.append(key)
    return keys


def expand_query(query: str) -> str:
    """Append contract vocabulary for any everyday phrases in the question."""
    lowered = query.lower()
    extra = [terms for phrase, terms in QUERY_SYNONYMS.items() if phrase in lowered]
    return " ".join([query, *extra])


class Retriever:
    """
    Hybrid Retriever combining:
    1. BM25 Keyword Search (lexical precision for specific terms & clause numbers)
    2. Dense Vector Search (semantic similarity for conceptual queries)
    3. Reciprocal Rank Fusion (RRF) to merge candidate lists
    4. Fast Cross-Validation / Reranking
    """

    def __init__(self):
        self.embedding_service = EmbeddingService()
        self.vector_store = VectorStore()
        self.bm25 = BM25Index()
        # All chunks in document order, to add neighbouring and cross-referenced context
        self.ordered_chunks: list[dict] = []

    def index_chunks(self, chunks: list[dict]) -> None:
        """Indexes chunks into the in-memory BM25 index."""
        self.bm25.index(chunks)
        # Chunk IDs are numbered in reading order ("chunk-0007")
        self.ordered_chunks = sorted(
            (
                {
                    "chunk_id": c.get("chunk_id", ""),
                    "text": c.get("text", ""),
                    "metadata": {
                        **(c.get("metadata") or {}),
                        "section": c.get("section") or (c.get("metadata") or {}).get("section") or "",
                    },
                }
                for c in chunks
            ),
            key=lambda c: c["chunk_id"],
        )

    def expand_context(self, results: list[dict]) -> list[dict]:
        """
        Add context the best matches depend on, after them:
        - the neighbouring piece of the same section, when a long section was split
        - the section a match refers to ("subject to Section 12.3", "as set out in Schedule B")
        Added chunks carry "context" saying why they were added.
        """
        if not results or not self.ordered_chunks:
            return results

        position = {c["chunk_id"]: i for i, c in enumerate(self.ordered_chunks)}
        included = {r["chunk_id"] for r in results}
        extras = []

        def add(chunk: dict, reason: str) -> None:
            included.add(chunk["chunk_id"])
            extras.append({**chunk, "context": reason})

        neighbours = 0
        for result in results[:3]:
            index = position.get(result["chunk_id"])
            section = (result.get("metadata") or {}).get("section") or ""
            if index is None or not section:
                continue
            for other in (index - 1, index + 1):
                if neighbours >= MAX_NEIGHBOURS or not 0 <= other < len(self.ordered_chunks):
                    continue
                chunk = self.ordered_chunks[other]
                if chunk["chunk_id"] not in included and chunk["metadata"].get("section") == section:
                    add(chunk, f"continues {section}")
                    neighbours += 1

        first_chunk_of = {}
        for chunk in self.ordered_chunks:
            key = section_key(chunk["metadata"].get("section", ""))
            if key:
                first_chunk_of.setdefault(key, chunk)

        references = 0
        # The continuation of a section is often where its exceptions are ("except under Clause 4")
        for result in results + list(extras):
            own = section_key((result.get("metadata") or {}).get("section", ""))
            for key in referenced_keys(result.get("text", "")):
                chunk = first_chunk_of.get(key)
                if references >= MAX_CROSS_REFERENCES or key == own or not chunk:
                    continue
                if chunk["chunk_id"] not in included:
                    add(chunk, f"referred to by {result['chunk_id']}")
                    references += 1

        return results + extras

    def vector_search(self, query: str, n_results: int = 8) -> list[dict]:
        """Perform semantic search using ChromaDB."""
        query_embedding = self.embedding_service.embed(query)

        results = self.vector_store.search(
            query_embedding=query_embedding,
            n_results=n_results,
        )

        raw_docs = results.get("documents") or []
        documents = raw_docs[0] if len(raw_docs) > 0 and raw_docs[0] is not None else []
        raw_meta = results.get("metadatas") or []
        metadatas = raw_meta[0] if len(raw_meta) > 0 and raw_meta[0] is not None else []
        raw_dist = results.get("distances") or []
        distances = raw_dist[0] if len(raw_dist) > 0 and raw_dist[0] is not None else []
        raw_ids = results.get("ids") or []
        ids = raw_ids[0] if len(raw_ids) > 0 and raw_ids[0] is not None else []

        output = []
        for i in range(len(documents)):
            output.append({
                "chunk_id": ids[i],
                "text": documents[i],
                "metadata": metadatas[i],
                "distance": distances[i],
                "vector_rank": i + 1,
            })

        return output

    def bm25_search(self, query: str, n_results: int = 8) -> list[dict]:
        """Perform lexical keyword search using BM25."""
        return self.bm25.search(query=query, top_k=n_results)

    def search(
        self,
        query: str,
        n_results: int = 5,
        rrf_k: int = 60,
        expand: bool = True,
    ) -> list[dict]:
        """
        Execute Hybrid Retrieval using Reciprocal Rank Fusion (RRF), then add the
        neighbouring and cross-referenced chunks the matches depend on (expand_context).
        Falls back gracefully to vector search if BM25 index is unpopulated.
        """
        results = self._hybrid_search(query=query, n_results=n_results, rrf_k=rrf_k)
        return self.expand_context(results) if expand else results

    def _hybrid_search(
        self,
        query: str,
        n_results: int,
        rrf_k: int,
    ) -> list[dict]:
        vector_results = self.vector_search(query=query, n_results=n_results * 2)

        # If BM25 index is not yet loaded in memory, try to populate from Chroma collection
        if self.bm25.corpus_size == 0:
            try:
                coll_data = self.vector_store.collection.get()
                if coll_data and coll_data.get("ids"):
                    c_ids = coll_data["ids"]
                    c_docs = coll_data["documents"]
                    c_metas = coll_data["metadatas"]
                    raw_chunks = [
                        {
                            "chunk_id": c_ids[i],
                            "text": c_docs[i],
                            "metadata": c_metas[i] if c_metas else {},
                        }
                        for i in range(len(c_ids))
                    ]
                    self.index_chunks(raw_chunks)
            except Exception:
                pass

        bm25_results = self.bm25_search(query=expand_query(query), n_results=n_results * 2)

        # If BM25 has no results or failed, return vector results directly
        if not bm25_results:
            return vector_results[:n_results]

        # Reciprocal Rank Fusion (RRF)
        # RRF_score(d) = 1/(k + rank_bm25) + 1/(k + rank_vec)
        chunk_scores: dict[str, float] = {}
        chunk_map: dict[str, dict] = {}

        for item in vector_results:
            cid = item["chunk_id"]
            rank = item["vector_rank"]
            chunk_scores[cid] = chunk_scores.get(cid, 0.0) + (1.0 / (rrf_k + rank))
            chunk_map[cid] = item

        for item in bm25_results:
            cid = item["chunk_id"]
            rank = item["bm25_rank"]
            chunk_scores[cid] = chunk_scores.get(cid, 0.0) + (1.0 / (rrf_k + rank))
            if cid not in chunk_map:
                chunk_map[cid] = item

        # Sort candidate chunks by fused RRF score descending
        sorted_cids = sorted(
            chunk_scores.keys(),
            key=lambda cid: chunk_scores[cid],
            reverse=True
        )

        fused_results = []
        for cid in sorted_cids[:n_results]:
            chunk_item = chunk_map[cid]
            chunk_item["rrf_score"] = round(chunk_scores[cid], 5)
            fused_results.append(chunk_item)

        return fused_results