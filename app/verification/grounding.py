import re


# Typographic characters PDFs use that LLMs usually rewrite as plain ASCII
_PUNCTUATION_MAP = str.maketrans({
    "‘": "'",
    "’": "'",
    "“": '"',
    "”": '"',
    "–": "-",
    "—": "-",
    " ": " ",
})

MIN_QUOTE_CHARS = 8


def normalize(text: str) -> str:
    """Lowercase, unify punctuation, and collapse whitespace/line wraps."""
    text = str(text or "").translate(_PUNCTUATION_MAP).lower()
    return re.sub(r"\s+", " ", text).strip()


# A sub-clause number at the start of a clause ("2.2 ", "12.1. "). A quote that runs across
# two sub-clauses often drops the number between them, which changes no words of the contract.
_CLAUSE_NUMBER = re.compile(r"(?:(?<=^)|(?<=[\s\"'(]))\d{1,3}(?:\.\d{1,3})+\.?\s")


def _strip_clause_numbers(text: str) -> str:
    return re.sub(r"\s+", " ", _CLAUSE_NUMBER.sub("", text)).strip()


def quote_in_text(quote: str, text: str) -> bool:
    """
    True when the quote appears verbatim in the text (ignoring case, whitespace,
    curly quotes and sub-clause numbers such as "2.2"). Ellipses are allowed:
    every fragment between "..." must appear in order.
    """
    q = _strip_clause_numbers(normalize(quote)).strip(" \"'")
    if len(q) < MIN_QUOTE_CHARS:
        return False

    haystack = _strip_clause_numbers(normalize(text))
    fragments = [f.strip(" .,;:") for f in re.split(r"\.{3}|…", q)]
    fragments = [f for f in fragments if f]
    if not fragments:
        return False

    position = 0
    for fragment in fragments:
        index = haystack.find(fragment, position)
        if index < 0:
            return False
        position = index + len(fragment)

    return True


# A sentence kept from a partly altered quote must be at least this long to count as evidence
MIN_SALVAGED_CHARS = 40


def split_quote_sentences(quote: str) -> list[str]:
    """A quote's sentences: split after . or ; when the next one starts a new sentence."""
    parts = re.split(r"(?<=[.;])\s+(?=[A-Z(\"'“])", str(quote or "").strip())
    return [p.strip() for p in parts if p.strip()]


def ground_evidence(finding: dict, evidence: list[dict]) -> dict:
    """
    Deterministically checks every quote in a finding against the retrieved
    contract chunks. Grounded quotes get their chunk ID, page, and section
    corrected to the chunk where the text was actually found.
    """
    # Imported here: chunk_models imports this module's punctuation map
    from app.chunking.chunk_models import page_of_quote

    grounded = []
    ungrounded = []

    def locate(quote: str) -> dict | None:
        return next((c for c in evidence if quote_in_text(quote, c.get("text", ""))), None)

    def grounded_item(item: dict, quote: str, match: dict, **extra) -> dict:
        metadata = match.get("metadata") or {}
        # A chunk can run over a page break, so find the page the quote itself is on
        page = page_of_quote(match, quote) or metadata.get("page_number", item.get("page"))
        return {
            **item,
            "quote": quote,
            "chunk_id": match.get("chunk_id", item.get("chunk_id")),
            "page": page,
            "section": metadata.get("section") or item.get("section"),
            "grounded": True,
            **extra,
        }

    for item in finding.get("evidence") or []:
        if not isinstance(item, dict):
            continue

        quote = item.get("quote", "")
        match = locate(quote)
        if match:
            grounded.append(grounded_item(item, quote, match))
            continue

        # A long quote with one altered phrase fails as a whole. Keep each of its sentences
        # that is exact on its own; the altered sentence is dropped, nothing is rewritten.
        salvaged = []
        sentences = split_quote_sentences(quote)
        if len(sentences) > 1:
            for sentence in sentences:
                sentence_match = locate(sentence) if len(sentence) >= MIN_SALVAGED_CHARS else None
                if sentence_match:
                    salvaged.append(grounded_item(item, sentence, sentence_match, trimmed_from=quote))
        if salvaged:
            grounded.extend(salvaged)
        else:
            ungrounded.append(item)

    return {
        "grounded": grounded,
        "ungrounded": ungrounded,
    }
