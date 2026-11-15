"""
Section-aware chunking.

The pages are joined into one text first and then cut at section headings, so a clause
that runs over a page break stays in one chunk. Each chunk records the page it starts
on, the page it ends on, and where each page begins inside it, so a quote can still be
cited to the right page.
"""

import json
import re

from app.auditing.obligation_extractor import ABBREVIATION_END
from app.chunking.chunk_models import DocumentChunk


# Matches major section headings such as:
# 10. TERMINATION
# 11. NON-SOLICITATION
# 14. TERM AND RENEWAL
#
# It intentionally does NOT match:
# 10.3 Provider may terminate...
SECTION_PATTERN = re.compile(
    r"(?<![\d.])"
    r"(\d{1,2})\.\s+"
    r"([A-Z][A-Z &\-]{2,})"
    r"(?=\s|$)"
)

# Lettered headings at the start of a line, in title case, ending in a full stop or the line:
# A. Description of Acquired Vehicle.
# C. Delivery of Acquired Vehicle and Conveyance of Title
# G. Indemnification of Attorneys Fees and out-of-pocket costs. Should any party ...
#
# It does NOT match a lettered sentence such as "A. The Seller shall deliver ...",
# because a heading has no duty or permission verb.
LETTERED_SECTION_PATTERN = re.compile(
    r"(?m)^[ \t]*"
    r"([A-Z])\.[ \t]+"
    r"([A-Z][^\n.]{2,80}?)"
    r"(?=\.(?:\s|$)|[ \t]*$)"
)

# Numbered headings in title or sentence case, on a line of their own:
# 1. Definitions
# 7. Limitation of Liability
TITLE_CASE_SECTION_PATTERN = re.compile(
    r"(?m)^[ \t]*"
    r"(\d{1,2})\.[ \t]+"
    r"([A-Z][A-Za-z'’&/,\- ]{2,60}?)"
    r"[ \t]*$"
)

# Article, Section and Clause headings, with or without a title:
# ARTICLE 5 – PAYMENT    Article IV: Confidentiality    SECTION 3    Clause 9. Liability
# "Section 12.3 shall survive" is a cross-reference, not a heading (decimal number, verb).
ARTICLE_PATTERN = re.compile(
    r"(?m)^[ \t]*"
    r"((?:ARTICLE|Article|SECTION|Section|CLAUSE|Clause)[ \t]+(?:\d{1,2}|[IVXLC]{1,7}))"
    r"(?![.\d]*\d)\b"
    r"(?:[ \t]*[.:\-–—][ \t]*|[ \t]+)?"
    r"([^\n]{0,80}?)"
    r"[ \t]*$"
)

# Schedules, annexures and the like, which follow the main sections:
# SCHEDULE A    Annexure 2 – Service Levels    EXHIBIT B: Pricing    APPENDIX
ANNEX_PATTERN = re.compile(
    r"(?m)^[ \t]*"
    r"((?:SCHEDULE|Schedule|ANNEXURE|Annexure|ANNEX|Annex|APPENDIX|Appendix|EXHIBIT|Exhibit|ATTACHMENT|Attachment)"
    r"(?:[ \t]+(?:[A-Z]|\d{1,2}|[IVX]{1,5}))?)\b"
    r"(?:[ \t]*[.:\-–—][ \t]*|[ \t]+)?"
    r"([^\n]{0,80}?)"
    r"[ \t]*$"
)

HEADING_VERB = re.compile(r"\b(?:shall|will|may|must|is|are|agrees?|hereby)\b", re.IGNORECASE)
MAX_TITLE_WORDS = 10


def _is_title(title: str) -> bool:
    """A heading title starts with a capital and does not read as a sentence."""
    return (
        bool(title)
        and title[0].isupper()
        and not HEADING_VERB.search(title)
        and len(title.split()) <= MAX_TITLE_WORDS
        and not title.endswith((",", ";"))
    )


# A line ending in one of these words runs on into the next line
RUNS_ON = re.compile(r"(?:,|\b(?:the|a|an|of|to|and|or|by|for|in|on|upon|with|at|from|that|under|per|see|its))$", re.IGNORECASE)


def _starts_paragraph(text: str, position: int) -> bool:
    """
    True when a heading at this position starts a new paragraph rather than continuing
    a wrapped sentence ("... as set out in" / "Schedule B. Late fees apply.").
    """
    before = text[:position].rstrip()
    if not before:
        return True
    previous = before.splitlines()[-1].strip()
    if previous[-1] in ".:;!?)" or previous.isupper():
        return True
    # A short line such as a table row or an address line, which is not mid-sentence
    return len(previous) < 40 and not RUNS_ON.search(previous)


def find_section_headings(text: str) -> list[tuple[int, str, str]]:
    """
    (position, label, title) of each major section heading, in order. The label is the
    number, letter or "ARTICLE 5" / "SCHEDULE A"; the title can be empty.
    """
    headings = [(m.start(), m.group(1), m.group(2).strip()) for m in SECTION_PATTERN.finditer(text)]

    for m in LETTERED_SECTION_PATTERN.finditer(text):
        title = m.group(2).strip()
        if HEADING_VERB.search(title) or len(title.split()) > MAX_TITLE_WORDS:
            continue
        headings.append((m.start(1), m.group(1), title))

    for m in TITLE_CASE_SECTION_PATTERN.finditer(text):
        title = m.group(2).strip()
        if title.isupper() or not _is_title(title) or len(title.split()) > 8:
            continue
        if not _starts_paragraph(text, m.start(1)):
            continue
        headings.append((m.start(1), m.group(1), title))

    for pattern in (ARTICLE_PATTERN, ANNEX_PATTERN):
        for m in pattern.finditer(text):
            label = re.sub(r"\s+", " ", m.group(1))
            title = m.group(2).strip().rstrip(".")
            if title and not _is_title(title):
                continue
            # "Schedule B." can be the end of a wrapped sentence; a heading starts a paragraph
            if not _starts_paragraph(text, m.start(1)):
                continue
            headings.append((m.start(1), label, title))

    # Several patterns can match the same line; keep the first match on each line
    kept = []
    for heading in sorted(headings):
        line_start = text.rfind("\n", 0, heading[0]) + 1
        if kept and text.rfind("\n", 0, kept[-1][0]) + 1 == line_start:
            continue
        kept.append(heading)
    return kept


def _section_name(label: str, title: str) -> str:
    return f"{label}. {title}" if title else label


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of each sentence, keeping "Pvt." and "e.g." inside their sentence."""
    spans = []
    start = 0
    for match in re.finditer(r"(?<=[.!?])\s+", text):
        if ABBREVIATION_END.search(text[start:match.start()]):
            continue
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def _piece_spans(text: str, max_chars: int) -> list[tuple[int, int]]:
    """
    Cut text into pieces of at most max_chars, between sentences where possible.
    Returns (start, end) offsets, so every piece is an exact slice of the text.
    """
    if len(text.strip()) <= max_chars:
        return [(0, len(text))]

    pieces = []
    current = None

    for start, end in _sentence_spans(text):
        # A single sentence over the limit can only be split between words
        while end - start > max_chars:
            if current:
                pieces.append(current)
                current = None
            cut = text.rfind(" ", start, start + max_chars)
            cut = cut if cut > start else start + max_chars
            pieces.append((start, cut))
            start = cut
            while start < end and text[start].isspace():
                start += 1

        if start >= end:
            continue
        if current and end - current[0] > max_chars:
            pieces.append(current)
            current = (start, end)
        else:
            current = (current[0] if current else start, end)

    if current:
        pieces.append(current)

    return pieces


def split_large_text(text: str, max_chars: int) -> list[str]:
    """Split oversized text without cutting sentences when possible."""
    return [text[a:b].strip() for a, b in _piece_spans(text, max_chars) if text[a:b].strip()]


def split_sections(text: str) -> list[tuple[str | None, str]]:
    """
    Split a document into major sections.

    "9. LIABILITY ... 10. TERMINATION ..." becomes
    [("9. LIABILITY", "..."), ("10. TERMINATION", "...")]
    """
    return [(name, text[a:b]) for a, b, name in _section_spans(text)]


def _section_spans(text: str) -> list[tuple[int, int, str | None]]:
    """(start, end, section name) of each section; text before the first heading has no name."""
    headings = find_section_headings(text)
    bounds = [(0, None)] + [(pos, _section_name(label, title)) for pos, label, title in headings]

    spans = []
    for index, (start, name) in enumerate(bounds):
        end = bounds[index + 1][0] if index + 1 < len(bounds) else len(text)
        # Trim surrounding whitespace, keeping the offsets exact
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if end > start:
            spans.append((start, end, name))
    return spans


def _join_pages(pages: list[dict]) -> tuple[str, list[tuple[int, int]]]:
    """All page texts as one string, and (offset, page number) where each page begins."""
    parts = []
    starts = []
    offset = 0
    for page in pages:
        text = (page.get("text") or "").strip()
        if not text:
            continue
        if parts:
            parts.append("\n")
            offset += 1
        starts.append((offset, int(page["page_number"])))
        parts.append(text)
        offset += len(text)
    return "".join(parts), starts


def _page_at(starts: list[tuple[int, int]], offset: int) -> int:
    page = starts[0][1]
    for start, number in starts:
        if start <= offset:
            page = number
    return page


def chunk_pages(
    pages: list[dict],
    max_chars: int = 1800
) -> list[DocumentChunk]:

    text, page_starts = _join_pages(pages)
    if not text:
        return []

    chunks = []

    for section_start, section_end, section_name in _section_spans(text):
        section_text = text[section_start:section_end]

        for piece_start, piece_end in _piece_spans(section_text, max_chars):
            start = section_start + piece_start
            end = section_start + piece_end
            while start < end and text[start].isspace():
                start += 1
            while end > start and text[end - 1].isspace():
                end -= 1
            if end <= start:
                continue

            first_page = _page_at(page_starts, start)
            last_page = _page_at(page_starts, end - 1)
            # Where each page begins, as an offset into this chunk's text
            page_map = [[0, first_page]] + [
                [offset - start, number] for offset, number in page_starts if start < offset < end
            ]

            chunks.append(
                DocumentChunk(
                    chunk_id=f"chunk-{len(chunks) + 1:04d}",
                    page_number=first_page,
                    end_page=last_page,
                    text=text[start:end],
                    section=section_name,
                    metadata={
                        "source": "pdf",
                        "page_number": first_page,
                        "end_page": last_page,
                        "page_map": json.dumps(page_map),
                        "section": section_name or "",
                    },
                )
            )

    return chunks


def search_text(chunk: dict) -> str:
    """
    The text to embed and keyword-index for a chunk: a context line (document and parties,
    plus an AI summary when enabled, see app/retrieval/contextualizer.py), its section
    heading, then its text. Only the first piece of a long section contains the heading,
    so later pieces would otherwise not be found by a search for the section's subject.
    The chunk's own text is unchanged; quotes are always checked against that.
    """
    metadata = chunk.get("metadata") or {}
    section = chunk.get("section") or metadata.get("section") or ""
    text = chunk.get("text", "")
    lines = [line for line in (metadata.get("context"), metadata.get("summary")) if line]
    if section and not text.lstrip().startswith(section):
        lines.append(section)
    return "\n".join(lines + [text])
