import json
import re

from pydantic import BaseModel, Field

from app.verification.grounding import _PUNCTUATION_MAP


class DocumentChunk(BaseModel):
    chunk_id: str
    # The page the chunk starts on; a chunk can run onto later pages (see end_page)
    page_number: int
    text: str
    section: str | None = None
    end_page: int | None = None
    metadata: dict = Field(default_factory=dict)


def page_map_of(chunk: dict) -> list[tuple[int, int]]:
    """
    [(character offset in the chunk text, page number), ...] for a chunk dict.
    Chunks stored in Chroma carry the map as a JSON string, since metadata must be flat.
    """
    metadata = chunk.get("metadata") or {}
    raw = chunk.get("page_map") or metadata.get("page_map")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    if raw:
        return [(int(offset), int(page)) for offset, page in raw]
    page = chunk.get("page_number") or metadata.get("page_number") or 1
    return [(0, int(page))]


def page_at(chunk: dict, index: int) -> int:
    """The page that the character at this offset of the chunk text is on."""
    page = page_map_of(chunk)[0][1]
    for offset, page_number in page_map_of(chunk):
        if offset <= index:
            page = page_number
    return page


def _normalized_with_offsets(text: str) -> tuple[str, list[int]]:
    """
    The text normalized the way grounding.normalize does it (punctuation unified,
    lowercase, whitespace collapsed), plus the original offset of every normalized character.
    """
    chars: list[str] = []
    offsets: list[int] = []
    in_space = False
    for index, char in enumerate(str(text or "").translate(_PUNCTUATION_MAP).lower()):
        if char.isspace():
            in_space = True
            continue
        if in_space and chars:
            chars.append(" ")
            offsets.append(index)
        in_space = False
        chars.append(char)
        offsets.append(index)
    return "".join(chars), offsets


def page_of_quote(chunk: dict, quote: str) -> int | None:
    """
    The page a quote from this chunk is on, or None if the quote is not in the chunk.
    Ignores case, whitespace and curly quotes, like the grounding check. With "...",
    the page of the first fragment is used.
    """
    haystack, offsets = _normalized_with_offsets(chunk.get("text", ""))
    needle = re.split(r"\.{3}|…", _normalized_with_offsets(quote)[0].strip(" \"'"))[0].strip(" .,;:")
    if not needle:
        return None
    position = haystack.find(needle)
    if position < 0:
        return None
    return page_at(chunk, offsets[position])


def page_label(metadata: dict) -> str:
    """"4", or "4-5" for a chunk that runs onto the next page, for the AI prompts."""
    first = metadata.get("page_number")
    last = metadata.get("end_page") or first
    return f"{first}-{last}" if last and first and last != first else str(first)
