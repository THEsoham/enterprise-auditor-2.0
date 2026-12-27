import re
import unicodedata


# Typographic characters PDFs use that LLMs usually rewrite as plain ASCII
_PUNCTUATION_MAP = {
    **dict.fromkeys(map(ord, "\u2018\u2019\u201a\u201b\u2032\u00b4`"), "'"),
    **dict.fromkeys(map(ord, "\u201c\u201d\u201e\u201f\u2033\u00ab\u00bb"), ""),
    **dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"), "-"),
    # A table row is written "| Item | Fee |"; the bars are layout, not contract words
    ord("|"): " ",
    # Quotation marks and backslashes: models drop or escape them inside JSON
    ord('"'): "", ord("\\"): "",
    # Invisible: soft hyphen, zero-width characters, word joiner, byte-order mark
    **dict.fromkeys([0x00AD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF], ""),
}

MIN_QUOTE_CHARS = 8
# With "..." in a quote, the text left out may be at most this long. Further apart, two
# unrelated clauses could be joined into a sentence the contract never says.
MAX_ELLIPSIS_GAP = 400

# A sub-clause number at the start of a clause ("2.2 ", "12.1. "). A quote that runs across
# two sub-clauses often drops the number between them, which changes no words of the contract.
_CLAUSE_NUMBER = re.compile(r"(?:(?<=^)|(?<=[\s\"'(]))\d{1,3}(?:\.\d{1,3})+\.?\s")
# A hyphen inside a word, with or without a line break after it ("termi-\nnate", "third-party").
# Only between letters: "10-15" must never become "1015".
_WORD_HYPHEN = re.compile(r"(?<=[^\W\d_])-\s*(?=[^\W\d_])")


def normalize_with_offsets(text: str) -> tuple[str, list[int]]:
    """
    The text as quotes are compared: lowercase, with punctuation and ligatures unified,
    whitespace collapsed, and in-word hyphens and sub-clause numbers left out. Also returns
    the original offset of every character kept, to find the page a quote is on.
    """
    chars: list[str] = []
    offsets: list[int] = []
    for index, original in enumerate(str(text or "")):
        mapped = _PUNCTUATION_MAP.get(ord(original), original)
        if "\ufb00" <= mapped <= "\ufb06":
            mapped = unicodedata.normalize("NFKC", mapped)
        for char in mapped.lower():
            if char.isspace():
                if not chars or chars[-1] == " ":
                    continue
                char = " "
            chars.append(char)
            offsets.append(index)

    for pattern in (_WORD_HYPHEN, _CLAUSE_NUMBER):
        joined = "".join(chars)
        dropped = {i for m in pattern.finditer(joined) for i in range(*m.span())}
        if dropped:
            chars = [c for i, c in enumerate(chars) if i not in dropped]
            offsets = [o for i, o in enumerate(offsets) if i not in dropped]
    while chars and chars[-1] == " ":
        chars.pop()
        offsets.pop()
    return "".join(chars), offsets


def find_quote(quote: str, text: str) -> tuple[int, int] | None:
    """
    (start, end) of the quote in the original text, or None when it is not there verbatim
    (see normalize_with_offsets for what is ignored). Ellipses are allowed: the fragments
    between "..." must appear in order and close together.
    """
    needle = normalize_with_offsets(quote)[0].strip(" \"'")
    if len(needle) < MIN_QUOTE_CHARS:
        return None
    fragments = [f.strip(" .,;:") for f in re.split(r"\.{3}|\u2026", needle)]
    fragments = [f for f in fragments if f]
    if not fragments:
        return None

    haystack, offsets = normalize_with_offsets(text)
    start = haystack.find(fragments[0])
    while start >= 0:
        end = start + len(fragments[0])
        for fragment in fragments[1:]:
            index = haystack.find(fragment, end, end + MAX_ELLIPSIS_GAP + len(fragment))
            if index < 0:
                break
            end = index + len(fragment)
        else:
            return offsets[start], offsets[end - 1] + 1
        start = haystack.find(fragments[0], start + 1)
    return None


def quote_in_text(quote: str, text: str) -> bool:
    return find_quote(quote, text) is not None


# Words that reverse or limit what follows them in a sentence
_REVERSING = re.compile(r"\b(?:not|no|never|neither|nor|unless|except|without|cannot)\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.;:!?]\s+(?=[\"'\u201c(]?[A-Z\d])")
MAX_LEAD_CHARS = 250


def restore_lead(quote: str, text: str) -> str | None:
    """
    The quote from the start of its sentence, when the part left off would reverse it:
    "liable for any loss" is word for word in "Provider shall not be liable for any loss".
    None when nothing important was left off.
    """
    span = find_quote(quote, text)
    if not span:
        return None
    sentence_start = 0
    for match in _SENTENCE_END.finditer(text):
        if match.end() > span[0]:
            break
        sentence_start = match.end()
    lead = text[sentence_start:span[0]]
    if len(lead) > MAX_LEAD_CHARS or not _REVERSING.search(lead):
        return None
    return re.sub(r"\s+", " ", text[sentence_start:span[1]]).strip()


MAX_DEBRIS_CHARS = 60
MIN_SIDE_CHARS = 20


def mark_skipped_debris(quote: str, text: str) -> str | None:
    """
    Models silently leave out code debris inside a clause (`sell {"data": [}] the data`), which
    makes a true quote inexact. Returns the contract's own words with "..." where the debris is.
    None when anything that reads like contract wording was left out: dropping "not" or
    "and the Customer" would change what the clause says.
    """
    words = normalize_with_offsets(quote)[0].strip(" '").split(" ")
    haystack, offsets = normalize_with_offsets(text)
    for cut in range(1, len(words)):
        before, after = " ".join(words[:cut]), " ".join(words[cut:])
        if min(len(before), len(after)) < MIN_SIDE_CHARS:
            continue
        start = haystack.find(before + " ")
        if start < 0:
            continue
        end = start + len(before)
        resume = haystack.find(" " + after, end, end + MAX_DEBRIS_CHARS + len(after) + 1)
        if resume < 0:
            continue
        skipped = haystack[end:resume]
        is_debris = (re.search(r"[{}<>]", skipped) and not re.search(r"\d", skipped)
                     and not _REVERSING.search(skipped) and len(re.findall(r"[^\W\d_]+", skipped)) <= 2)
        if is_debris:
            last = resume + len(after)
            first_part = text[offsets[start]:offsets[end - 1] + 1]
            return f"{first_part} ... {text[offsets[resume + 1]:offsets[last] + 1]}"
    return None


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
        whole_sentence = restore_lead(quote, match.get("text", ""))
        if whole_sentence:
            extra["extended_from"], quote = quote, whole_sentence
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

        repaired = next(((marked, c) for c in evidence
                         if (marked := mark_skipped_debris(quote, c.get("text", "")))), None)
        if repaired:
            grounded.append(grounded_item(item, *repaired, trimmed_from=quote))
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
