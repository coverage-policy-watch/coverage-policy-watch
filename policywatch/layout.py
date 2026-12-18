"""Reading order for PDF pages, with table rows kept together.

A PDF has no tables, only words at positions. Reading a two-column table the
obvious way runs one row's rule into the next row's, which changes what the
policy says. Here each page is split into stretches of plain text and tables.
A table is read row by row, with a mark between cells and a mark after each
row. Where the rows cannot be matched with confidence, the columns are read one
after the other instead, so that text from two cells is never blended.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import median

CELL = "␟"  # between two cells of one row
ROW = "␞"  # after a row, or wherever text on either side does not run on
MARKS = re.compile(f"[{CELL}{ROW}]")

_MARKER = re.compile(r"^(?:[•●◦▪■□➢✓\-–*-]|o|\(?(?:[ivxIVX]{1,4}|[A-Za-z]|\d{1,2})[.)])$")
_GUTTER = 7.0  # points of empty space that separate two columns
_DATE = re.compile(r"^\(?(?:\d{1,2}[/-](?:\d{1,2}[/-])?\d{2,4}|[A-Z][a-z]{2,8}\.? (?:\d{1,2}, )?\d{4})\)?$")
_OPENS = re.compile(r"^[^a-z,;.)]")  # how the first line of a cell starts
_NS = "{http://www.w3.org/1999/xhtml}"


@dataclass
class Line:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def middle(self) -> float:
        return (self.y0 + self.y1) / 2


def plain(text: str) -> str:
    """The text without table marks."""
    return re.sub(r"\s+", " ", MARKS.sub(" ", text)).strip()


def pdf_pages(body: bytes) -> list[list[Line]]:
    with tempfile.TemporaryDirectory() as folder:
        source, out = Path(folder, "in.pdf"), Path(folder, "out.xml")
        source.write_bytes(body)
        subprocess.run(
            ["pdftotext", "-enc", "UTF-8", "-bbox-layout", str(source), str(out)], capture_output=True, check=True
        )
        xml = out.read_text("utf-8", "replace")
    tree = ET.fromstring(re.sub(r"[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]", "", xml))
    pages = []
    for page in tree.iter(f"{_NS}page"):
        lines = []
        for node in page.iter(f"{_NS}line"):
            lines += _cut_at_wide_gaps(
                [Line(*(float(w.get(k)) for k in ("xMin", "yMin", "xMax", "yMax")), w.text) for w in node.iter(f"{_NS}word") if (w.text or "").strip()]
            )
        pages.append(lines)
    return pages


def _cut_at_wide_gaps(words: list[Line]) -> list[Line]:
    """One line of words, or several where a gap shows that two table cells were read as one line."""
    gaps = [b.x0 - a.x1 for a, b in zip(words, words[1:])]
    wide = max(_GUTTER, 2.5 * median(gaps)) if gaps else 0
    out: list[Line] = []
    for word, gap in zip(words, [None, *gaps]):
        if gap is None or gap > wide:
            out.append(Line(word.x0, word.y0, word.x1, word.y1, word.text))
        else:
            last = out[-1]
            last.x1, last.text = max(last.x1, word.x1), f"{last.text} {word.text}"
            last.y0, last.y1 = min(last.y0, word.y0), max(last.y1, word.y1)
    return out


def _rows(lines: list[Line]) -> list[list[Line]]:
    """Lines that share a height on the page, left to right, top to bottom."""
    rows: list[list[Line]] = []
    for line in sorted(lines, key=lambda l: (l.middle, l.x0)):
        last = rows[-1] if rows else None
        if last and abs(line.middle - last[0].middle) <= 0.45 * min(line.y1 - line.y0, last[0].y1 - last[0].y0):
            last.append(line)
        else:
            rows.append([line])
    out = []
    for row in rows:
        merged: list[Line] = []
        for line in sorted(row, key=lambda l: l.x0):
            last = merged[-1] if merged else None
            # A bullet or "a." belongs to the text it introduces, however far it is indented.
            if last and (
                line.x0 - last.x1 < 4 or (_MARKER.match(last.text.split()[-1]) and line.x0 - last.x1 < 40 and len(last.text) < 5)
            ):
                last.x1, last.text = max(last.x1, line.x1), f"{last.text} {line.text}"
                last.y0, last.y1 = min(last.y0, line.y0), max(last.y1, line.y1)
            else:
                merged.append(Line(line.x0, line.y0, line.x1, line.y1, line.text))
        out.append(merged)
    return out


def _columns(rows: list[list[Line]]) -> list[tuple[float, float]]:
    """Spans of the page that hold text, separated by empty gutters."""
    spans: list[list[float]] = []
    for line in sorted((l for row in rows for l in row), key=lambda l: l.x0):
        if spans and line.x0 - spans[-1][1] < _GUTTER:
            spans[-1][1] = max(spans[-1][1], line.x1)
        else:
            spans.append([line.x0, line.x1])
    return [(a, b) for a, b in spans]


def _stretches(rows: list[list[Line]]) -> list[tuple[bool, list[list[Line]]]]:
    """Split a page into (is_table, rows). A table keeps at least one empty gutter all the way down."""
    out: list[tuple[bool, list[list[Line]]]] = []
    at = 0
    while at < len(rows):
        if len(rows[at]) < 2 or len(_columns(rows[at : at + 1])) < 2:  # no gap wide enough for columns
            if not out or out[-1][0]:
                out.append((False, []))
            out[-1][1].append(rows[at])
            at += 1
            continue
        end, last_multi = at + 1, at
        while end < len(rows):
            columns = _columns(rows[at : end + 1])
            if len(columns) < 2:
                break
            if len(rows[end]) > 1:
                last_multi = end
            end += 1
        # Below the last row with two cells, text to the right still belongs, and so
        # does text on the left that carries on from the line above at the usual spacing.
        end = last_multi + 1
        columns = _columns(rows[at:end])
        while end < len(rows) and len(rows[end]) == 1:
            line, above = rows[end][0], rows[end - 1][0]
            on_right = line.x0 >= columns[1][0] - 2
            runs_on = line.x1 <= columns[1][0] - _GUTTER and line.y0 - above.y0 <= 1.3 * (above.y1 - above.y0)
            if not on_right and not runs_on:
                break
            end += 1
        out.append((True, rows[at:end]))
        at = end
    return out


def _steps(lines: list[Line]) -> list[float]:
    """Distance from each line down to the next, in units of the text's own height."""
    return [(b.y0 - a.y0) / max(min(a.y1 - a.y0, b.y1 - b.y0), 1) for a, b in zip(lines, lines[1:])]


def _cell_starts(lines: list[Line], usual: float) -> list[int]:
    """Indexes where a new cell or paragraph begins: a wider step than between wrapped lines."""
    return [0] + [i + 1 for i, step in enumerate(_steps(lines)) if step > usual * 1.12] if lines else []


def _join(lines: list[Line]) -> str:
    return "\n".join(line.text for line in lines)


def _cut_rows(columns: list[list[Line]], starts: list[float]) -> str:
    """The table cut into rows at the given heights."""
    out = []
    edges = [float("-inf"), *starts, float("inf")]  # first, the end of a row that began on the page before
    for top, bottom in zip(edges, edges[1:]):
        cells = [_join([l for l in column if top - 4.5 <= l.y0 < bottom - 4.5]) for column in columns]
        if any(cells):
            out.append(f" {CELL}\n".join(c for c in cells if c) + f" {ROW}")
    return "\n".join(out)


def _table(rows: list[list[Line]]) -> str:
    spans = _columns(rows)
    columns: list[list[Line]] = [[] for _ in spans]
    for row in rows:
        for line in row:
            columns[next(i for i, (a, b) in enumerate(spans) if a - 1 <= line.x0 <= b + 1)].append(line)
    labels, rest = columns[0], columns[1:]
    steps = sorted(step for column in columns for step in _steps(column) if step > 0.8)
    usual = steps[len(steps) // 10] if steps else 1.2

    def near(a: float, b: float) -> bool:
        return abs(a - b) <= 4.5

    # Every label on its own line of the table (codes, states): one row per label. A
    # label that wraps is told apart by its second line, which starts in lower case
    # or stands beside one that does.
    beside_label = [[l for column in rest for l in column if near(l.y0, label.y0)] for label in labels]
    one_line_labels = len(labels) >= 3 and all(
        others and all(_OPENS.match(l.text) for l in [label, *others]) for label, others in zip(labels, beside_label)
    )
    if one_line_labels and all(len(row) == len(spans) for row in rows):
        return "\n".join(f" {CELL} ".join(line.text for line in row) + f" {ROW}" for row in rows)

    # A column of dates, as in a revision history: each date is a row of its own.
    for column in columns:
        dates = [line for line in column if _DATE.match(line.text.strip())]
        if len(dates) < 2 or len(dates) < len(column) - 1:
            continue
        above = [line for other in columns if other is not column for line in other if line.y0 < dates[0].y0 - 4.5]
        level = all(any(near(d.y0, l.y0) for other in columns if other is not column for l in other) for d in dates)
        if level and (not above or max(l.y0 for l in above) <= min(l.y0 for c in columns for l in c) + 4.5):
            return _cut_rows(columns, [d.y0 for d in dates])

    # Otherwise a row starts where a label starts and some other cell starts beside it.
    starts = [labels[i].y0 for i in _cell_starts(labels, usual)]
    beside = [line.y0 for column in rest for i, line in enumerate(column) if i in set(_cell_starts(column, usual))]
    sure = [y for y in starts if any(near(y, other) for other in beside)]
    if len(sure) >= 2 and len(sure) >= 0.8 * len(starts):
        return _cut_rows(columns, sure)

    if one_line_labels:
        return _cut_rows(columns, [label.y0 for label in labels])

    # Rows not certain: one column after the other, never across.
    out = []
    for column in columns:
        cuts = _cell_starts(column, usual) + [len(column)]
        out += [_join(column[a:b]) + f" {ROW}" for a, b in zip(cuts, cuts[1:])]
    return "\n".join(out)


def _line_key(text: str) -> str:
    # Page numbers differ per page, so mask them; other digits (codes) stay distinct.
    text = re.sub(r"(?i)\bpage\s*\|?\s*\d+(\s+of\s+\d+)?", "page #", text.strip())
    return re.sub(r"^(\S{0,12}) ?\b\d{1,3}$", r"\1 #", text)  # "14", "MED153 2"


def _without_running_lines(pages: list[list[Line]]) -> list[list[Line]]:
    """Drop running headers and footers: the same line at the same height on most pages.

    The height matters. A line holding only "and" can recur on every page of a
    policy, and dropping it would change "all of these" into "any of these".
    """
    pages = [p for p in pages if p]
    if len(pages) < 4:
        return pages

    def spots(line: Line) -> tuple:
        # Neighboring bands overlap, so a header that shifts by a point or two still matches.
        key, band = _line_key(line.text), round(line.y0 / 8)
        return (key, band), (key, band + 1)

    seen: Counter[tuple] = Counter()
    for page in pages:
        seen.update({spot for line in page for spot in spots(line)})
    # Left and right pages often differ, so a line on just over 40% of pages counts.
    cutoff = len(pages) * 0.4
    return [[line for line in page if max(seen[s] for s in spots(line)) <= cutoff] for page in pages]


def page_text(lines: list[Line]) -> str:
    out = []
    for is_table, rows in _stretches(_rows(lines)):
        if is_table and sum(len(row) > 1 for row in rows) >= 2:
            out.append(f"{ROW}\n{_table(rows)}")
        else:
            out += [" ".join(line.text for line in row) for row in rows]
    return "\n".join(out)


def pdf_text(body: bytes) -> str:
    return "\n".join(page_text(page) for page in _without_running_lines(pdf_pages(body)))
