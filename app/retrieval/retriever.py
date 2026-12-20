import os
import re
import time

from dotenv import load_dotenv

from app import diagnostics
from app.retrieval.bm25 import BM25Index
from app.retrieval.reranker import Reranker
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
MAX_CROSS_REFERENCES = 4
# How many steps of "A refers to B, B refers to C" to follow
MAX_REFERENCE_HOPS = 2
MAX_DEFINITIONS = 2

# Candidates collected by hybrid search before the reranker picks the best
MIN_CANDIDATES = 20

# Contracts up to this size are given to the Auditor whole instead of searched
# (about 4 characters per token). 0 turns whole-document mode off.
# Kept small enough to fit, with the instructions, in a local model's 12K-token context
DEFAULT_FULL_CONTEXT_MAX_TOKENS = 6000

# Defined terms: "Fees" means ...; "Services" shall have the meaning ...; (the "Effective Date")
_QUOTE_OPEN = "\"\u201c"
_QUOTE_CLOSE = "\"\u201d"
DEFINITION_PATTERNS = [
    re.compile(rf"[{_QUOTE_OPEN}]([A-Z][\w\- ]{{1,40}}?)[{_QUOTE_CLOSE}]\s+(?:shall\s+)?mean"),
    re.compile(rf"[{_QUOTE_OPEN}]([A-Z][\w\- ]{{1,40}}?)[{_QUOTE_CLOSE}]\s+(?:shall\s+have|has)\s+the\s+meaning"),
    re.compile(rf"\((?:the\s+|each,?\s+an?\s+|together,?\s+the\s+|collectively,?\s+the\s+)?[{_QUOTE_OPEN}]([A-Z][\w\- ]{{1,40}}?)[{_QUOTE_CLOSE}]\)"),
]
# Defined terms that name the parties or the contract itself; linking them adds nothing
UNLINKED_TERMS = {
    "agreement", "party", "parties", "customer", "provider", "client", "vendor", "supplier",
    "buyer", "seller", "company", "contractor", "consultant", "licensor", "licensee",
    "landlord", "tenant", "service provider", "purchaser",
}


def full_context_max_chars() -> int:
    try:
        tokens = int(os.getenv("FULL_CONTEXT_MAX_TOKENS", DEFAULT_FULL_CONTEXT_MAX_TOKENS))
    except ValueError:
        tokens = DEFAULT_FULL_CONTEXT_MAX_TOKENS
    return max(tokens, 0) * 4


def find_definitions(chunks: list[dict]) -> dict[str, str]:
    """{defined term: chunk ID where it is defined}, first definition wins."""
    definitions: dict[str, str] = {}
    for chunk in chunks:
        for pattern in DEFINITION_PATTERNS:
            for match in pattern.finditer(chunk.get("text", "")):
                term = match.group(1).strip()
                if term.lower() not in UNLINKED_TERMS:
                    definitions.setdefault(term, chunk["chunk_id"])
    return definitions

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


# Where a numbered sub-clause starts in the text: a line beginning "4.3 Provider shall ..."
CLAUSE_START = re.compile(r"(?:^|\n)[ \t]*(\d{1,2}(?:\.\d{1,2}){1,3})\.?[ \t]+(?=[A-Z(\"\u201c])")
# "Section 4.3", "Clause 16.2(b)", "paragraph 4.3", "sub-clause 7.1", "§ 5.2"
WORDED_CLAUSE_REFERENCE = re.compile(
    r"(?:\b(?i:sections?|clauses?|articles?|paragraphs?|paras?\.?|sub-?clauses?|sub-?sections?)|§)"
    r"\s*(\d{1,2}(?:\.\d{1,2}){1,3})"
)
# A bare "4.3" ("as set out in 4.3 above", "Sections 4.3 and 16.2"). Not a decimal inside a
# figure: no digit, currency sign or point before it, and no "%" or further digits after it.
BARE_CLAUSE_REFERENCE = re.compile(r"(?<![\w.,$\u20ac\u00a3\u20b9/-])(\d{1,2}(?:\.\d{1,2}){1,3})(?![\d%]|\.\d)")


def find_clause_starts(text: str) -> list[str]:
    """Numbers of the sub-clauses that start in this text ("4.3"), in order."""
    return [m.group(1) for m in CLAUSE_START.finditer(text or "")]


def referenced_clauses(text: str, known: set[str] | dict) -> list[str]:
    """
    Sub-clause numbers the text refers to, in order. A bare number counts only when a
    clause with exactly that number exists (known), so "1.5 times" or "2.0" are ignored,
    and a clause's own label at the start of a line is not a reference.
    """
    text = text or ""
    found = []
    for match in WORDED_CLAUSE_REFERENCE.finditer(text):
        found.append((match.start(1), match.group(1)))
    worded = {pos for pos, _ in found}
    for match in BARE_CLAUSE_REFERENCE.finditer(text):
        if match.start(1) in worded or match.group(1) not in known:
            continue
        line_start = text.rfind("\n", 0, match.start(1)) + 1
        if not text[line_start:match.start(1)].strip():
            continue  # "4.3 Provider shall ..." labels the clause; it does not refer to it
        found.append((match.start(1), match.group(1)))
    numbers = []
    for _, number in sorted(found):
        if number not in numbers:
            numbers.append(number)
    return numbers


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
        # Defined term -> chunk ID of its definition
        self.definitions: dict[str, str] = {}
        # Sub-clause number ("4.3") -> chunk ID where that clause starts
        self.clause_chunks: dict[str, str] = {}
        self.reranker = Reranker()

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
        self.definitions = find_definitions(self.ordered_chunks)
        self.clause_chunks = {}
        for chunk in self.ordered_chunks:
            for number in find_clause_starts(chunk["text"]):
                self.clause_chunks.setdefault(number, chunk["chunk_id"])

    def _ensure_loaded(self) -> None:
        """Load the indexed document from Chroma when this retriever has not seen it yet."""
        if self.bm25.corpus_size:
            return
        try:
            coll_data = self.vector_store.collection.get()
            if coll_data and coll_data.get("ids"):
                c_ids = coll_data["ids"]
                c_docs = coll_data["documents"]
                c_metas = coll_data["metadatas"]
                self.index_chunks([
                    {
                        "chunk_id": c_ids[i],
                        "text": c_docs[i],
                        "metadata": c_metas[i] if c_metas else {},
                    }
                    for i in range(len(c_ids))
                ])
        except Exception:
            pass

    def whole_document(self) -> list[dict] | None:
        """
        Every chunk in reading order when the contract is short enough to give the Auditor in
        full, so no clause can be missed by search. None for longer contracts.
        """
        limit = full_context_max_chars()
        if not limit or not self.ordered_chunks:
            return None
        if sum(len(c["text"]) for c in self.ordered_chunks) > limit:
            return None
        return [dict(c) for c in self.ordered_chunks]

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
        chunk_by_id = {c["chunk_id"]: c for c in self.ordered_chunks}

        def reference_targets(result: dict) -> list[tuple[dict, str]]:
            """(chunk, label) for each clause or section the result's text refers to."""
            text = result.get("text", "")
            targets = []
            # Exact sub-clauses first: "Clause 4.3" goes to the chunk where 4.3 starts,
            # which in a long, split section 4 is not necessarily its first piece
            exact_sections = set()
            for number in referenced_clauses(text, self.clause_chunks):
                chunk = chunk_by_id.get(self.clause_chunks.get(number, ""))
                if chunk:
                    targets.append((chunk, f"Clause {number}"))
                    exact_sections.add(("num", number.split(".")[0]))
            # Whole sections and schedules: "Clause 4", "Schedule B", or a sub-clause
            # whose start could not be found in the text
            own = section_key((result.get("metadata") or {}).get("section", ""))
            for key in referenced_keys(text):
                chunk = first_chunk_of.get(key)
                if chunk and key != own and key not in exact_sections:
                    label = f"Schedule {key[1]}" if key[0] == "annex" else f"Section {key[1]}"
                    targets.append((chunk, label))
            return targets

        # The continuation of a section is often where its exceptions are ("except under Clause 4"),
        # and a referenced clause can itself refer on ("subject to 4.3" -> 4.3 "save as in 16.2")
        references = 0
        frontier = results + list(extras)
        for _ in range(MAX_REFERENCE_HOPS):
            added_now = []
            for result in frontier:
                for chunk, label in reference_targets(result):
                    if references >= MAX_CROSS_REFERENCES:
                        break
                    if chunk["chunk_id"] in included:
                        continue
                    add(chunk, f"{label}, referred to by {result['chunk_id']}")
                    added_now.append(extras[-1])
                    references += 1
            frontier = added_now
            if not frontier:
                break

        # Defined terms the matches use ("Confidential Information", "Fees") and where they are defined
        definitions = 0
        for result in results + list(extras):
            text = result.get("text", "")
            for term, chunk_id in self.definitions.items():
                if definitions >= MAX_DEFINITIONS or chunk_id in included:
                    continue
                if re.search(rf"\b{re.escape(term)}\b", text):
                    chunk = self.ordered_chunks[position[chunk_id]] if chunk_id in position else None
                    if chunk:
                        add(chunk, f"defines \"{term}\"")
                        definitions += 1

        return results + extras

    def vector_search(self, query: str, n_results: int = 8, query_embedding: list[float] | None = None) -> list[dict]:
        """Perform semantic search using ChromaDB."""
        if query_embedding is None:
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
        extra_queries: list[str] | None = None,
        sections: list[str] | None = None,
    ) -> list[dict]:
        """
        Find the evidence for a question:
        1. A short contract is returned whole, in reading order (whole_document).
        2. Otherwise hybrid search (BM25 + embeddings) runs for the question and each of
           extra_queries, and Reciprocal Rank Fusion merges every ranked list.
        3. The reranker reorders the ~20 candidates by how well each answers the question.
        4. Chunks from the target sections get up to n_results - 2 of the places.
        5. Neighbouring pieces, cross-referenced sections and definitions are added.
        """
        self._ensure_loaded()
        started = time.perf_counter()

        whole = self.whole_document()
        if whole is not None:
            # Measurement only: retrieval and reranking were skipped, the Auditor reads everything
            diagnostics.record("retrieval", mode="whole_document", query=query, seconds=0.0,
                               evidence=[diagnostics.chunk_ref(c) for c in whole])
            return whole

        queries = [query] + [q for q in (extra_queries or []) if q and q != query]
        n_candidates = max(MIN_CANDIDATES, n_results * 4)
        candidates = self._fused_search(queries, n_candidates=n_candidates, rrf_k=rrf_k)

        sections = [s for s in (sections or []) if s]
        if sections:
            # Make sure the target sections are among the candidates
            have = {c["chunk_id"] for c in candidates}
            candidates += [
                dict(c) for c in self.ordered_chunks
                if c["metadata"].get("section") in sections and c["chunk_id"] not in have
            ]

        fused_order = [diagnostics.chunk_ref(c) for c in candidates] if diagnostics.active() else []
        reranked = len(candidates) > n_results
        if reranked:
            with diagnostics.purpose("rerank"):
                candidates = self.reranker.rerank(query, candidates)

        results = self._select(candidates, n_results=n_results, sections=sections)
        evidence = self.expand_context(results) if expand else results
        if diagnostics.active():
            # Measurement only: each stage's ranked list, to score where the right clause landed
            diagnostics.record(
                "retrieval",
                mode="search",
                query=query,
                # Includes the reranker, which may call a model
                seconds=round(time.perf_counter() - started, 3),
                n_results=n_results,
                corpus_chunks=len(self.ordered_chunks),
                reranker=self.reranker.backend if reranked else "skipped",
                # The reranker keeps the original order when it fails; then no chunk has a score
                reranker_failed=reranked and self.reranker.backend != "none"
                and not any("rerank_score" in c for c in candidates),
                fused=fused_order,
                reranked=[diagnostics.chunk_ref(c) for c in candidates] if reranked else fused_order,
                selected=[diagnostics.chunk_ref(c) for c in results],
                evidence=[diagnostics.chunk_ref(c) for c in evidence],
            )
        return evidence

    @staticmethod
    def _select(candidates: list[dict], n_results: int, sections: list[str]) -> list[dict]:
        """
        The best n_results candidates, with up to n_results - 2 places kept for the target
        sections, so the answer's own section is read first but other sections still fit
        (an exception or a definition is often elsewhere).
        """
        if not sections:
            return candidates[:n_results]
        quota = max(1, n_results - 2)
        in_section = [c for c in candidates if (c.get("metadata") or {}).get("section") in sections][:quota]
        chosen = {c["chunk_id"] for c in in_section}
        rest = [c for c in candidates if c["chunk_id"] not in chosen][: n_results - len(in_section)]
        chosen |= {c["chunk_id"] for c in rest}
        # Keep the reranked order
        return [c for c in candidates if c["chunk_id"] in chosen]

    def _fused_search(self, queries: list[str], n_candidates: int, rrf_k: int) -> list[dict]:
        """
        Run vector and BM25 search for every query and merge all the ranked lists with
        Reciprocal Rank Fusion: score(chunk) = sum over lists of 1 / (k + rank).
        """
        try:
            embeddings = self.embedding_service.embed_batch(queries)
        except Exception:
            embeddings = [None] * len(queries)

        ranked_lists = []
        for text, embedding in zip(queries, embeddings):
            ranked_lists.append(self.vector_search(query=text, n_results=n_candidates, query_embedding=embedding))
            ranked_lists.append(self.bm25_search(query=expand_query(text), n_results=n_candidates))

        scores: dict[str, float] = {}
        chunk_map: dict[str, dict] = {}
        for ranked in ranked_lists:
            for rank, item in enumerate(ranked, start=1):
                cid = item["chunk_id"]
                scores[cid] = scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)
                chunk_map.setdefault(cid, item)

        ordered = sorted(scores, key=lambda cid: scores[cid], reverse=True)[:n_candidates]
        fused = []
        for cid in ordered:
            item = dict(chunk_map[cid])
            item["rrf_score"] = round(scores[cid], 5)
            fused.append(item)
        return fused

    def _hybrid_search(
        self,
        query: str,
        n_results: int,
        rrf_k: int,
    ) -> list[dict]:
        vector_results = self.vector_search(query=query, n_results=n_results * 2)

        self._ensure_loaded()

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