"""
Reads a DOCX file directly, without converting it to PDF first.

A DOCX is a zip of XML files; the body lives in word/document.xml. Paragraphs are
<w:p> elements and tables are <w:tbl> elements made of rows (<w:tr>) and cells (<w:tc>).
Reading the XML keeps tables as real rows and columns, which a text-to-PDF
conversion flattens into loose lines. Automatic clause numbers are worked out from
word/numbering.xml, and tracked deletions and struck-through words are left out.
"""

import io
import re
import zipfile
import xml.etree.ElementTree as ET

from app.ingestion.table_extractor import TableData, TableExtractor

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# DOCX files have no fixed pages, so tables from them carry this page number
NO_PAGE = 0


MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
# Tracked changes: deleted text, and the old place of moved text, are no longer in the contract.
# Fallback repeats a text box for old versions of Word.
NOT_CONTRACT = {f"{W}del", f"{W}moveFrom", MC_FALLBACK}
# Containers whose paragraphs and tables belong to the body (content controls, tracked insertions)
WRAPPERS = {f"{W}sdt", f"{W}sdtContent", f"{W}ins", f"{W}moveTo", f"{W}customXml"}
MAX_XML_BYTES = 60 * 1024 * 1024


def _part(content: bytes, name: str) -> ET.Element | None:
    """One XML file of the DOCX, or None. The size is checked first: a small zip can unpack to gigabytes."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        if name not in z.namelist():
            return None
        if z.getinfo(name).file_size > MAX_XML_BYTES:
            raise ValueError("the document is too large to read")
        return ET.fromstring(z.read(name))


def _body(content: bytes) -> ET.Element:
    root = _part(content, "word/document.xml")
    if root is None:
        raise ValueError("it is not a Word document")
    body = root.find(f"{W}body")
    return body if body is not None else root


def _blocks(element: ET.Element):
    """Paragraphs and tables in reading order, including those inside content controls."""
    for child in element:
        if child.tag in (f"{W}p", f"{W}tbl"):
            yield child
        elif child.tag in WRAPPERS:
            yield from _blocks(child)


def _on(properties: ET.Element | None, name: str) -> bool:
    """Whether a formatting switch such as <w:strike/> is set (w:val="0" turns it off)."""
    node = properties.find(f"{W}{name}") if properties is not None else None
    return node is not None and node.get(f"{W}val", "true").lower() not in {"0", "false", "off"}


def _text(element: ET.Element) -> str:
    """Text of a paragraph or cell without deleted or struck-through words; tabs and breaks as spaces."""
    parts = []

    def walk(node: ET.Element) -> None:
        if node.tag in NOT_CONTRACT:
            return
        if node.tag == f"{W}r":
            properties = node.find(f"{W}rPr")
            if _on(properties, "strike") or _on(properties, "dstrike"):
                return
        if node.tag == f"{W}t":
            parts.append(node.text or "")
        elif node.tag == f"{W}noBreakHyphen":
            parts.append("-")
        elif node.tag in (f"{W}tab", f"{W}br", f"{W}cr") :
            parts.append(" ")
        for child in node:
            walk(child)

    walk(element)
    return "".join(parts).strip()


class _Numbering:
    """
    The numbers Word shows in front of clauses. Word stores "4.2" as a counter, not as text, so
    reading the text alone loses every clause number, and with them the sections and
    cross-references ("subject to Clause 4.2").
    """

    def __init__(self, content: bytes):
        self.levels: dict[str, dict[int, dict]] = {}   # numId -> level -> format
        self.shared: dict[str, str] = {}               # numId -> abstract list, which holds the count
        self.styles: dict[str, tuple[str, int]] = {}   # paragraph style -> (numId, level)
        self.headings: set[str] = set()                # styles that are headings
        self.counts: dict[str, dict[int, int]] = {}
        numbering, styles = _part(content, "word/numbering.xml"), _part(content, "word/styles.xml")

        def value(node, name, default=None):
            found = node.find(f"{W}{name}") if node is not None else None
            return found.get(f"{W}val", default) if found is not None else default

        abstract = {}
        for node in numbering.findall(f"{W}abstractNum") if numbering is not None else []:
            abstract[node.get(f"{W}abstractNumId")] = {
                int(level.get(f"{W}ilvl", 0)): {
                    "format": value(level, "numFmt", "decimal"),
                    "text": value(level, "lvlText", ""),
                    "start": int(value(level, "start", 1)),
                }
                for level in node.findall(f"{W}lvl")
            }
        for node in numbering.findall(f"{W}num") if numbering is not None else []:
            number_id, base = node.get(f"{W}numId"), value(node, "abstractNumId")
            self.levels[number_id], self.shared[number_id] = abstract.get(base, {}), base
        for style in styles.findall(f"{W}style") if styles is not None else []:
            style_id, properties = style.get(f"{W}styleId"), style.find(f"{W}pPr")
            if re.match(r"heading [12]$", (value(style, "name") or "").lower()):
                self.headings.add(style_id)
            numbered = properties.find(f"{W}numPr") if properties is not None else None
            if numbered is not None and value(numbered, "numId"):
                self.styles[style_id] = (value(numbered, "numId"), int(value(numbered, "ilvl", 0)))

    def label(self, paragraph: ET.Element) -> str:
        """The number in front of this paragraph ("4.2", "(a)"), counting it; "" when it has none."""
        properties = paragraph.find(f"{W}pPr")
        if properties is None:
            return ""
        style = properties.find(f"{W}pStyle")
        number_id, level = self.styles.get(style.get(f"{W}val") if style is not None else "", (None, 0))
        direct = properties.find(f"{W}numPr")
        if direct is not None:
            id_node, level_node = direct.find(f"{W}numId"), direct.find(f"{W}ilvl")
            number_id = id_node.get(f"{W}val") if id_node is not None else number_id
            level = int(level_node.get(f"{W}val", 0)) if level_node is not None else level
        formats = self.levels.get(number_id or "", {})
        if level not in formats or formats[level]["format"] in ("bullet", "none"):
            return ""

        counts = self.counts.setdefault(self.shared[number_id], {})
        counts[level] = counts.get(level, formats[level]["start"] - 1) + 1
        for deeper in [k for k in counts if k > level]:
            del counts[deeper]

        def shown(match: re.Match) -> str:
            index = int(match.group(1)) - 1
            fmt = formats.get(index, {"format": "decimal", "start": 1})
            return _format_number(counts.get(index, fmt["start"]), fmt["format"])

        return re.sub(r"%(\d)", shown, formats[level]["text"]).strip()

    def is_heading(self, paragraph: ET.Element) -> bool:
        style = paragraph.find(f"{W}pPr/{W}pStyle")
        return style is not None and style.get(f"{W}val") in self.headings


def _format_number(number: int, kind: str) -> str:
    if kind in ("lowerLetter", "upperLetter"):
        letter = chr(ord("a") + (number - 1) % 26) * ((number - 1) // 26 + 1)
        return letter if kind == "lowerLetter" else letter.upper()
    if kind in ("lowerRoman", "upperRoman"):
        roman = ""
        for value, sign in ((100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
            roman += sign * (number // value)
            number %= value
        return roman if kind == "lowerRoman" else roman.upper()
    return str(number)


def _rows(table: ET.Element) -> list[list[str]]:
    """Rows of a table; text of a nested table stays inside the cell that holds it."""
    rows = []
    for row in table.findall(f"{W}tr"):
        cells = [" ".join(filter(None, (_text(p) for p in cell.iter(f"{W}p")))) for cell in row.findall(f"{W}tc")]
        if any(cells):
            rows.append(cells)
    return rows


def docx_to_text(content: bytes) -> str:
    """
    Body text in reading order: one line per paragraph, and one line per table row
    with its cells separated by " | ", so each row stays together when chunked.
    """
    lines = []
    numbering = _Numbering(content)
    for block in _blocks(_body(content)):
        if block.tag == f"{W}p":
            text = _text(block)
            label = numbering.label(block) if text else ""
            if label:
                text = f"{label} {text}"
            elif text and numbering.is_heading(block) and not re.match(r"[\dA-Z]{1,4}[.)]|[A-Z]+ \d", text):
                # Marks an unnumbered Word heading for the chunker, the way Markdown does
                text = f"## {text}"
            if text:
                lines.append(text)
        elif block.tag == f"{W}tbl":
            lines.extend(" | ".join(cells) for cells in _rows(block))
    return "\n".join(lines)


def extract_docx_tables(content: bytes) -> list[TableData]:
    """Tables in a DOCX, classified and risk-checked the same way as PDF tables."""
    analyzer = TableExtractor()
    tables = []
    for index, block in enumerate((b for b in _blocks(_body(content)) if b.tag == f"{W}tbl"), start=1):
        rows = _rows(block)
        if not rows:
            continue
        headers, body = rows[0], rows[1:]
        table_type = analyzer._classify_table(headers)
        risks = analyzer._analyze_pricing_risks(headers, body, NO_PAGE) if table_type == "pricing_tiers" else []
        tables.append(TableData(
            table_id=f"table-docx-{index}",
            page_number=NO_PAGE,
            table_type=table_type,
            headers=headers,
            rows=body,
            markdown=analyzer._to_markdown(headers, body),
            risks=risks,
        ))
    return tables
