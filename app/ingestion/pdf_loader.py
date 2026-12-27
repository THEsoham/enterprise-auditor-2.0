"""
Reads the text of a PDF page by page, and notes what the text alone would miss.

Beyond plain text, this:
- removes headers, footers and page numbers that repeat on every page
- leaves out struck-through text (deleted wording in redlined drafts)
- adds the values typed into fillable form fields
- restores the ₹ sign when a PDF draws it with a symbol font
- reads pages that have no text layer (scans) with OCR when Tesseract is installed,
  and otherwise reports them, so nothing is lost without a warning
- collects reviewer comments, which are not contract text, for the report
- rejoins words hyphenated over a line break, and drops invisible characters
- takes out sentences that give orders to an AI reviewer, and reports text a reader cannot see
"""

import re
import shutil
from collections import Counter
from pathlib import Path

import pymupdf

from app.ingestion.text_cleanup import join_broken_words, remove_ai_instructions, strip_invisible

# Fonts that hold symbols rather than letters (same list as the table extractor)
SYMBOL_FONTS = ("dingbat", "symbol", "rupee", "wingding")

# Running headers and footers sit in the top or bottom margin of the page
EDGE_ZONE = 0.12

# A line is a running header/footer when it sits at a page edge on this share of pages
REPEAT_SHARE = 0.5
MIN_REPEAT_PAGES = 3

PAGE_NUMBER_LINE = re.compile(
    r"^(?:page\s+)?[-–—\s]*(\d{1,4})[-–—\s]*(?:(?:of|/)\s*\d{1,4})?$", re.IGNORECASE
)

# A strike line runs through the middle of the letters; an underline sits at the bottom
STRIKE_BAND = (0.35, 0.72)
MAX_LINE_THICKNESS = 2.0
MIN_STRIKE_COVER = 0.6

COMMENT_TYPES = {"Text", "FreeText", "Highlight", "Underline", "Squiggly", "StrikeOut", "Caret", "Ink", "Popup"}

# Typeset ligatures ("ﬁ" in "conﬁdential") as plain letters, so keyword checks, search
# and quote matching see the same words a reader does
LIGATURES = str.maketrans({
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
    "ﬅ": "st", "ﬆ": "st",
})


def normalize_ligatures(text: str) -> str:
    return text.translate(LIGATURES)


def load_pdf(pdf_path: str | Path) -> list[dict]:
    """
    Extract text from a PDF while preserving page numbers.

    Returns:
        [
            {
                "page_number": 1,
                "text": "Extracted text..."
            }
        ]
    """
    pages, _ = load_pdf_with_notes(pdf_path)
    return pages


def load_pdf_with_notes(pdf_path: str | Path) -> tuple[list[dict], dict]:
    """
    Pages as load_pdf returns them, plus notes on what needed special handling:
    {
        "pages_without_text": [3],        # no text could be read from these pages
        "ocr_pages": [3],                 # read with OCR
        "struck_text": [{"page": 2, "text": "..."}],
        "form_fields": [{"page": 1, "name": "...", "value": "..."}],
        "comments": [{"page": 4, "type": "Text", "text": "..."}],
        "removed_header_footer_lines": 12,
        "hidden_text": [{"page": 5, "text": "..."}],       # white or tiny text; kept in the audit
        "ai_instructions": [{"page": 5, "text": "..."}],   # removed from the audit
    }
    """
    pdf_path = Path(pdf_path)

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("The provided file must be a PDF.")

    notes = {
        "pages_without_text": [],
        "ocr_pages": [],
        "struck_text": [],
        "form_fields": [],
        "comments": [],
        "removed_header_footer_lines": 0,
        "hidden_text": [],
        "ai_instructions": [],
    }
    page_lines: list[list[str]] = []
    page_zones: list[list[str | None]] = []

    with pymupdf.open(pdf_path) as document:
        for page_index, page in enumerate(document):
            page_number = page_index + 1
            struck = _struck_rects(page)
            lines, zones, struck_words = _page_lines(page, struck)
            hidden = _hidden_text(page)
            if hidden:
                notes["hidden_text"].append({"page": page_number, "text": hidden})
            if struck_words:
                notes["struck_text"].append({"page": page_number, "text": " ".join(struck_words)})

            if not any(line.strip() for line in lines):
                ocr_text = _ocr_page(page)
                if ocr_text:
                    lines = ocr_text.splitlines()
                    zones = [None] * len(lines)
                    notes["ocr_pages"].append(page_number)

            # Some PDFs already show a typed-in value in the page text; only add the ones that are missing
            page_text = "\n".join(lines)
            fields = [(name, value) for name, value in _form_fields(page) if value not in page_text]
            for name, value in fields:
                notes["form_fields"].append({"page": page_number, "name": name, "value": value})
            if fields:
                # Typed-in values are not part of the page text, so add them where the AI can read them
                lines += [f"{name}: {value}" for name, value in fields]
                zones += [None] * len(fields)

            notes["comments"] += [{"page": page_number, **c} for c in _comments(page)]
            page_lines.append(lines)
            page_zones.append(zones)

    notes["removed_header_footer_lines"] = _remove_running_lines(page_lines, page_zones)

    texts = [strip_invisible(normalize_ligatures("\n".join(lines))) for lines in page_lines]
    vocabulary = "\n".join(texts)
    pages = []
    for page_index, text in enumerate(texts):
        text, orders = remove_ai_instructions(join_broken_words(text, vocabulary).strip())
        notes["ai_instructions"] += [{"page": page_index + 1, "text": order} for order in orders]
        if not text:
            notes["pages_without_text"].append(page_index + 1)
        pages.append({"page_number": page_index + 1, "text": text})

    return pages, notes


def _page_lines(page, struck: list) -> tuple[list[str], list[str | None], list[str]]:
    """
    The page's lines in the same order get_text("text") gives them, with struck-through
    characters left out and symbol-font rupee signs restored. Also returns, per line,
    "top" or "bottom" when it sits in a page margin, and the struck-through words.
    """
    lines = []
    zones = []
    struck_words = []
    height = page.rect.height or 1

    for block in page.get_text("rawdict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            chars = [(span, c) for span in line["spans"] for c in span["chars"]]
            kept = []
            removed = []
            for index, (span, char) in enumerate(chars):
                text = char["c"]
                if struck and _is_struck(pymupdf.Rect(char["bbox"]), struck):
                    removed.append(text)
                    continue
                if removed and removed[-1] != " ":
                    removed.append(" ")
                if text in {"n", "I"} and any(name in span["font"].lower() for name in SYMBOL_FONTS):
                    following = chars[index + 1][1]["c"] if index + 1 < len(chars) else ""
                    if following.isdigit():
                        text = "₹"
                kept.append(text)

            word = "".join(removed).strip()
            if word:
                struck_words.append(re.sub(r"\s+", " ", word))
            # Removing a struck word can leave a double space behind
            lines.append(re.sub(r" {2,}", " ", "".join(kept)) if removed else "".join(kept))
            y0, y1 = line["bbox"][1], line["bbox"][3]
            zones.append("top" if y1 <= EDGE_ZONE * height else "bottom" if y0 >= (1 - EDGE_ZONE) * height else None)

    return lines, zones, struck_words


# Text smaller than this cannot be read on paper or at normal zoom
MIN_READABLE_SIZE = 4.0
WHITE = 0xF8


def _hidden_text(page) -> str:
    """
    Text a reader would not see: white on a white page, or tiny. White text on a filled shape or
    an image (a dark table header) is visible, so it does not count.
    """
    spans = [
        span for block in page.get_text("dict")["blocks"] if block.get("type") == 0
        for line in block["lines"] for span in line["spans"] if span["text"].strip()
    ]

    def is_white(span: dict) -> bool:
        color = span["color"]
        return min(color >> 16 & 255, color >> 8 & 255, color & 255) >= WHITE

    suspects = [s for s in spans if s["size"] < MIN_READABLE_SIZE or is_white(s)]
    if not suspects:
        return ""
    try:
        backgrounds = [
            pymupdf.Rect(d["rect"]) for d in page.get_drawings() if d.get("fill") and min(d["fill"]) < 0.95
        ]
    except Exception:
        backgrounds = []
    backgrounds += [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()]

    def on_background(span: dict) -> bool:
        x0, y0, x1, y1 = span["bbox"]
        middle = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
        return any(middle in rect for rect in backgrounds)

    hidden = [s["text"].strip() for s in suspects if s["size"] < MIN_READABLE_SIZE or not on_background(s)]
    # A few characters are footnote marks or layout leftovers
    text = " ".join(hidden)
    return text if len(text) >= 20 else ""


def _struck_rects(page) -> list:
    """Thin horizontal lines drawn on the page, and strike-out annotations."""
    rects = []
    try:
        drawings = page.get_drawings()
    except Exception:
        drawings = []

    for path in drawings:
        for item in path.get("items", []):
            if item[0] == "l":
                p1, p2 = item[1], item[2]
                if abs(p1.y - p2.y) <= 1.0 and abs(p1.x - p2.x) > 3:
                    y = (p1.y + p2.y) / 2
                    rects.append(pymupdf.Rect(min(p1.x, p2.x), y, max(p1.x, p2.x), y))
            elif item[0] == "re":
                rect = item[1]
                if rect.height <= MAX_LINE_THICKNESS and rect.width > 3:
                    y = (rect.y0 + rect.y1) / 2
                    rects.append(pymupdf.Rect(rect.x0, y, rect.x1, y))

    for annot in page.annots() or []:
        if annot.type[1] == "StrikeOut":
            vertices = annot.vertices or []
            # Each struck line is a quad of four points; strike through its middle
            for i in range(0, len(vertices) - 3, 4):
                quad = pymupdf.Quad(vertices[i:i + 4]).rect
                y = (quad.y0 + quad.y1) / 2
                rects.append(pymupdf.Rect(quad.x0, y, quad.x1, y))

    return rects


def _is_struck(char_rect, struck: list) -> bool:
    height = char_rect.height
    if height <= 0 or char_rect.width <= 0:
        return False
    top = char_rect.y0 + STRIKE_BAND[0] * height
    bottom = char_rect.y0 + STRIKE_BAND[1] * height
    for line in struck:
        if top <= line.y0 <= bottom:
            cover = min(char_rect.x1, line.x1) - max(char_rect.x0, line.x0)
            if cover >= MIN_STRIKE_COVER * char_rect.width:
                return True
    return False


def _form_fields(page) -> list[tuple[str, str]]:
    fields = []
    try:
        widgets = list(page.widgets() or [])
    except Exception:
        widgets = []
    for widget in widgets:
        value = str(widget.field_value or "").strip()
        if not value or value.lower() in {"off", "false", "no"}:
            continue
        if widget.field_type_string in ("CheckBox", "RadioButton"):
            value = "checked"
        name = (widget.field_label or widget.field_name or "Form field").strip()
        fields.append((name, value))
    return fields


def _comments(page) -> list[dict]:
    comments = []
    for annot in page.annots() or []:
        kind = annot.type[1]
        content = str((annot.info or {}).get("content") or "").strip()
        if kind in COMMENT_TYPES and content:
            comments.append({"type": kind, "text": content})
    return comments


def ocr_available() -> bool:
    """True when Tesseract is installed, so scanned pages can be read."""
    return shutil.which("tesseract") is not None


def _ocr_page(page) -> str:
    """Text of a scanned page via Tesseract, or "" when Tesseract is not installed."""
    if not ocr_available():
        return ""
    try:
        textpage = page.get_textpage_ocr(full=True, dpi=300)
        return page.get_text("text", textpage=textpage).strip()
    except Exception:
        return ""


# A numbered line ("4. PAYMENT", "4.1 Provider shall ...") is contract text, never a running header
NUMBERED_LINE = re.compile(r"^\s*\d{1,2}(?:\.\d+)*[.)]?\s+\S")


def _edge_slots(lines: list[str], zones: list[str | None]) -> list[tuple[int, str]]:
    """
    (line index, slot) for every non-empty line that sits in the top or bottom margin of
    the page. The slot is "top" or "bottom", so a header only matches a header.
    Position decides, not reading order: a header stamped onto the page after the body
    text (by a watermark or Bates-numbering tool) comes out last, but still sits at the top.
    """
    return [(i, zones[i]) for i, line in enumerate(lines) if line.strip() and zones[i]]


def _repeat_key(line: str) -> str:
    """Page numbers and dates change from page to page, so compare lines without digits."""
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line.strip().lower()))


def _remove_running_lines(page_lines: list[list[str]], page_zones: list[list[str | None]]) -> int:
    """
    Drop running headers/footers and page-number lines from every page, in place.
    Returns how many lines were removed.
    """
    if len(page_lines) < 2:
        return 0

    counts = Counter()
    for lines, zones in zip(page_lines, page_zones):
        counts.update({(slot, _repeat_key(lines[i])) for i, slot in _edge_slots(lines, zones)})

    needed = max(MIN_REPEAT_PAGES, REPEAT_SHARE * len(page_lines))
    running = {key for key, n in counts.items() if n >= needed and len(key[1]) > 1}

    removed = 0
    for page_index, lines in enumerate(page_lines):
        drop = set()
        for i, slot in _edge_slots(lines, page_zones[page_index]):
            line = lines[i].strip()
            number = PAGE_NUMBER_LINE.match(line)
            # A bare number is only a page number when it is this page's number
            if number and int(number.group(1)) == page_index + 1:
                drop.add(i)
            elif (slot, _repeat_key(line)) in running and not NUMBERED_LINE.match(line):
                drop.add(i)
        if drop:
            page_lines[page_index] = [line for i, line in enumerate(lines) if i not in drop]
            removed += len(drop)

    return removed
