"""
Put extracted tables back into the page text as Markdown rows.

Plain text extraction reads a table cell by cell, one cell per line:

    Platform subscription
    8,000
    Monthly

so the AI has to guess which number belongs to which item. The table extractor already knows
the rows; this module finds each row's cells in the page text and replaces those lines with
one row line ("| Platform subscription | 8,000 | Monthly |"), keeping everything else as is.
A row whose cells cannot be found exactly, in order, is left untouched.
"""
import re

# A table can carry on over this many pages after the one it starts on
MAX_PAGES_SPANNED = 3


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def _match_row(lines: list[str], start: int, cells: list[str]) -> int | None:
    """
    If the row's cells appear as consecutive lines from `start` (a long cell may wrap over
    several lines), return the index just after the row's last line; otherwise None.
    """
    i = start
    for cell in cells:
        target = _norm(cell)
        if not target:
            continue
        built = ""
        while i < len(lines):
            line = _norm(lines[i])
            i += 1
            if not line:
                continue
            built = f"{built} {line}".strip()
            if built == target:
                break
            if not target.startswith(built):
                return None
        else:
            return None
    return i


def _row_line(cells: list[str]) -> str:
    return "| " + " | ".join(" ".join(str(c or "").split()) for c in cells) + " |"


def inject_tables(pages: list[dict], tables: list[dict]) -> int:
    """
    Replace each table row's cell-per-line text with a Markdown row, in place.
    Rows are searched in order from the page the table starts on, so a table that
    runs onto the next page is followed there. Returns how many rows were replaced.
    """
    lines_by_page = {p["page_number"]: p["text"].split("\n") for p in pages}
    replaced = 0

    for table in tables:
        page = table.get("page_number") or 1
        headers = list(table.get("headers") or [])
        rows = ([headers] if any(headers) else []) + [list(r) for r in table.get("rows") or []]
        cursor_page, cursor_line = page, 0

        for index, cells in enumerate(rows):
            if sum(1 for c in cells if _norm(c)) < 2:
                continue  # a single cell is ordinary text; nothing to line up
            found = None
            for p in range(cursor_page, page + MAX_PAGES_SPANNED + 1):
                lines = lines_by_page.get(p)
                if lines is None:
                    continue
                first = _norm(next(c for c in cells if _norm(c)))
                start_from = cursor_line if p == cursor_page else 0
                for i in range(start_from, len(lines)):
                    if _norm(lines[i]) and first.startswith(_norm(lines[i])):
                        end = _match_row(lines, i, cells)
                        if end is not None:
                            found = (p, i, end)
                            break
                if found:
                    break
            if not found:
                continue

            p, i, end = found
            new_lines = [_row_line(cells)]
            if index == 0 and cells == headers:
                new_lines.append("| " + " | ".join("---" for _ in cells) + " |")
            lines_by_page[p][i:end] = new_lines
            cursor_page, cursor_line = p, i + len(new_lines)
            replaced += 1

    for p in pages:
        p["text"] = "\n".join(lines_by_page[p["page_number"]])
    return replaced
