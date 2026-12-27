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
# "The price is 10. THE BUYER shall pay it": a number that ends a sentence, not a heading
MID_SENTENCE = re.compile(r"[a-z,$\u20ac\u00a3\u20b9][ \t]*$")

# Lettered headings at the start of a line, in title case, ending in a full stop or the line:
# A. Description of Acquired Vehicle.
# C. Delivery of Acquired Vehicle and Conveyance of Title
# G. Indemnification of Attorneys Fees and out-of-pocket costs. Should any party ...
#
# It does NOT match a lettered sentence such as "A. The Seller shall deliver ...",
# because a heading has no duty or permission verb.
LETTERED_SECTION_PATTERN = re.compile(
    r"(?m)^[ \t]*"
    r"([IVX]{2,5}|[A-Z])\.[ \t]+"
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

# Other ways a numbered heading is written on a line of its own. The separator is optional, so
# these also need a title that reads like one, and the weaker ones the next number in sequence:
# 7. CUSTOMER'S DATA    8. FEES, TAXES & INVOICES    2. Fees:    9) Suspension
# § 11 Liability    12 - INDEMNITY    6 CHARGES    ## 3. Term    **4. SUPPORT**
NUMBERED_LINE_PATTERN = re.compile(
    r"(?m)^[ \t]*(?:#{1,4}[ \t]+)?(?:\*\*|__)?"
    r"(?P<sign>§[ \t]*)?(?P<number>\d{1,2})(?P<separator>[ \t]*[.):\-–—])?[ \t]+"
    r"(?P<title>[A-Z][^\n|]{2,80}?)"
    r"(?:\*\*|__)?[ \t]*$"
)
# A title that runs into its text: "2. Fees. Customer shall pay ...", as US contracts often do
RUN_IN_PATTERN = re.compile(
    r"(?m)^[ \t]*(?P<number>\d{1,2})\.[ \t]+(?P<title>[A-Z][A-Za-z'’&/,\- ]{2,60}?)\.[ \t]+(?=[A-Z\"“(])"
)
# Headings without numbers, used only when the document has no numbered ones
MARKDOWN_HEADING_PATTERN = re.compile(r"(?m)^[ \t]*#{1,4}[ \t]+(?P<title>[^\n#|][^\n|]{1,80}?)[ \t]*#*[ \t]*$")
CAPS_LINE_PATTERN = re.compile(r"(?m)^[ \t]*(?P<title>[A-Z][A-Z0-9'’&/,()\- ]{3,70}[A-Z)])[ \t]*:?[ \t]*$")
# An unnumbered capital line is a heading only with this much text under it, so table labels
# and address lines are not
MIN_CAPS_SECTION_CHARS = 60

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
    # Only the line before matters, so a long document is not copied for every heading
    before = text[max(0, position - 500):position].rstrip()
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
    headings = [
        (m.start(), m.group(1), m.group(2).strip()) for m in SECTION_PATTERN.finditer(text)
        if not MID_SENTENCE.search(text[_line_start(text, m.start()):m.start()])
    ]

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

    headings += _loose_numbered_headings(text, headings)
    kept = _one_per_line(text, headings)
    if len(kept) < 2:
        kept = _one_per_line(text, kept + _unnumbered_headings(text))
    return kept


def _line_start(text: str, position: int) -> int:
    return text.rfind("\n", 0, position) + 1


def _one_per_line(text: str, headings: list[tuple[int, str, str]]) -> list[tuple[int, str, str]]:
    """
    Several patterns can match the same line. Keep the first, unless a later one read more of
    the title ("INTELLECTUAL PROPERTY/WORK PRODUCT", not "INTELLECTUAL").
    """
    kept: list[tuple[int, str, str]] = []
    for heading in sorted(headings):
        if kept and _line_start(text, kept[-1][0]) == _line_start(text, heading[0]):
            if heading[1] == kept[-1][1] and heading[2].startswith(kept[-1][2]):
                kept[-1] = (kept[-1][0], heading[1], heading[2])
            continue
        kept.append(heading)
    return kept


def _loose_numbered_headings(text: str, found: list[tuple[int, str, str]]) -> list[tuple[int, str, str]]:
    """
    Headings in the less common numbered styles. A numbered list item can look the same, so
    outside capitals with a full stop the number must also carry on the section count.
    """
    candidates = []
    for m in NUMBERED_LINE_PATTERN.finditer(text):
        title = m.group("title").strip().rstrip(":.").strip()
        # The heading starts at its first printed character: "## 3.", "**4." or "§ 11"
        start = m.start() + len(m.group(0)) - len(m.group(0).lstrip())
        if not _is_title(title) or not _starts_paragraph(text, start):
            continue
        capitals = title.isupper()
        separator = (m.group("separator") or "").strip()
        if not separator and not m.group("sign") and not capitals:
            continue  # "14 Harbourline Road" is an address
        certain = capitals and separator == "."
        candidates.append((start, m.group("number"), title, certain))
    for m in RUN_IN_PATTERN.finditer(text):
        title = m.group("title").strip()
        if _is_title(title) and len(title.split()) <= 6 and _starts_paragraph(text, m.start("number")):
            candidates.append((m.start("number"), m.group("number"), title, False))

    accepted = []
    known = sorted((pos, int(label)) for pos, label, _ in found if label.isdigit())
    for start, label, title, certain in sorted(candidates):
        before = [n for pos, n in known if pos < start]
        after = [n for pos, n in known if pos > start]
        number = int(label)
        in_sequence = number == (before[-1] if before else 0) + 1 and all(n > number for n in after[:1])
        on_known_line = any(_line_start(text, pos) == _line_start(text, start) for pos, _ in known)
        if certain or in_sequence or on_known_line:
            accepted.append((start, label, title))
            if not on_known_line:
                known = sorted([*known, (start, number)])
    return accepted


def _unnumbered_headings(text: str) -> list[tuple[int, str, str]]:
    """Markdown headings, else lines in capitals that have a paragraph under them."""
    marked = [(m.start("title"), m.group("title").strip(" *_"), "") for m in MARKDOWN_HEADING_PATTERN.finditer(text)]
    if len(marked) >= 2:
        return marked
    lines = [m for m in CAPS_LINE_PATTERN.finditer(text)
             if _is_title(m.group("title")) and _starts_paragraph(text, m.start("title"))]
    ends = [m.start() for m in lines[1:]] + [len(text)]
    headings = [
        (m.start("title"), m.group("title").strip(), "") for m, end in zip(lines, ends)
        if len(text[m.end():end].strip()) >= MIN_CAPS_SECTION_CHARS
    ]
    return headings if len(headings) >= 2 else []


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
