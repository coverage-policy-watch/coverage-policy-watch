"""Text extraction, normalization, and change classification.

Everything here is pure (no network), so it can be tested offline.
"""

from __future__ import annotations

import hashlib
import html
import re

from . import layout, sections

_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
DATE = r"(?:\d{1,2}/\d{1,2}/\d{2,4}|" + _MONTH + r"\s+\d{1,2},\s+\d{4}|\d{1,2}/\d{2,4})"

# Labels are matched in reading order and each date goes to the oldest label still
# waiting for one. Insurers often print two labels and then two values.
_META_TOKEN = re.compile(
    r"(?P<next_review>Next (?:Annual )?Review(?: Date)?)"
    r"|(?P<last_review>(?:Last Review(?:ed)?|Last Revised|Annual Review|Date of Last Revision)(?: Date)?)"
    r"|(?P<origin>Original Policy Date|Date Of Origin|Original Effective Date)"
    r"|(?P<effective>(?:Effective|Publish)(?: Date)?)"
    r"|(?P<date>" + DATE + r")",
    re.I,
)
_HEADER_CHARS = 1200
_LABEL_REACH = 90

# A document must mention the topic to count as a real copy of the policy.
TOPIC = re.compile(r"gender|transgender|dysphoria", re.I)

_PROCEDURE_CODE = r"(?=[0-9A-Z]*\d)(?=[0-9A-Z]*[A-Z])[0-9][0-9A-HJ-NP-Z]{6}"  # ICD-10-PCS, such as 0NQN4ZZ
_CODE_START = re.compile(r"^\W*(?:" + _PROCEDURE_CODE + r"\b|\d{5}\b|\d{4}[A-Z]\b|[A-Z]\d{4}\b|[A-Z]\d{2}(?:\.[0-9A-Z]{1,4})?\b)")
_CODE_TOKEN = re.compile(r"\b(?:\d{5}|\d{4}[A-Z]|[A-V]\d{4}|[A-Z]\d{2}\.[0-9A-Z]{1,4})\b")
_CODE_TABLE = re.compile(r"Code Description|CPT codes?|HCPCS|ICD-10", re.I)
_REFERENCE = re.compile(
    r"et al\b|\bdoi\b|\bAccessed\b|\bPMID\b|\b(?:19|20)\d{2};\s*\d+|https?://|\bRetrieved\b", re.I
)
_BOILERPLATE = re.compile(r"Copyright|All rights reserved|Skip to Main Content|Table of Contents", re.I)
_DATE_WORDS = re.compile(
    r"review|effective|revis|copyright|©|approved|updated|version|archived|page \d+", re.I
)


# Words that mark a line as a rule even when it also carries a date.
_RULE_WORDS = re.compile(
    r"\b(?:must|not|cover\w*|requir\w*|age[ds]?|years?|months?|members?|individuals?|surg\w*|treatments?|therap\w*)\b", re.I
)


def is_pdf(body: bytes, content_type: str = "") -> bool:
    return body[:5] == b"%PDF-" or "pdf" in content_type.lower()


def html_to_text(body: bytes) -> str:
    text = body.decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>", " ", text)
    # Marks keep one table row's words from running into the next row's.
    text = re.sub(r"(?i)</t[dh]\s*>", f" {layout.CELL} ", text)
    text = re.sub(r"(?i)</tr\s*>", f" {layout.ROW} ", text)
    # A quoted attribute may hold ">" (some sites keep whole paragraphs in one), so
    # attributes are stepped over whole before the simpler rule mops up the rest.
    inside = r"""[^<>"']*(?:(?:"[^"]*"|'[^']*')[^<>"']*)*"""
    text = re.sub(rf"(?i)</?(?:p|div|li|tr|h[1-6]|br|td|th|ul|ol|table|section)\b{inside}>", "\n", text)
    text = re.sub(rf"</?[a-zA-Z]{inside}>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    # Blue Cross NC prints its page builder's settings ("lh-padding-top none") as hidden text.
    text = re.sub(r"\blh-[a-z-]+\s+[\w-]+", " ", text)
    return html.unescape(text)


def extract_text(body: bytes, content_type: str = "") -> str:
    if is_pdf(body, content_type):
        return layout.pdf_text(body)
    return html_to_text(body)


def _rejoin_connectives(parts: list[str]) -> list[str]:
    """Put a lone "and" or "or" back on the sentence before it, and drop stray marks.

    "Age 18; and" splits after the semicolon. Losing that last word would hide a
    change from "all of these" to "any of these".
    """
    out: list[str] = []
    for part in (p.strip() for p in parts):
        if len(layout.plain(part)) > 3:
            out.append(part)
        elif re.search(r"[A-Za-z]{2,}|\d", part):
            if out:
                out[-1] += f" {part}"
            else:
                out.append(part)
    return out


def sentences(text: str) -> list[str]:
    """Split into sentence-like units that survive PDF reflow.

    Line breaks move when a PDF is re-typeset, so lines are joined first and
    the text is re-split on sentence punctuation and bullets.
    """
    # Contents-page dot leaders and the page number after them. The number must not
    # run into a date: Cigna prints "Effective Date ........ 9/15/2026".
    text = re.sub(r"(?:\.\s?){4,}\s*(?:\d{1,3}(?![\d/]))?", " ", text)
    text = re.sub(r"(?i)\bpage\s*[|:]?\s*\d+\s+of\s+\d+", " ", text)  # running page marks
    text = re.sub(rf"(?:\s*{layout.CELL})+(?=\s*{layout.ROW})", " ", text)  # empty cells at a row's end
    units: list[str] = []
    for row in re.split(rf"(?<={layout.ROW})", re.sub(r"\s+", " ", text)):
        parts = re.split(r"(?<=[.;:?!])\s+|\s[•●◦▪o]\s(?=[A-Z])", row.rstrip(layout.ROW))
        parts = _rejoin_connectives(parts)
        if row.endswith(layout.ROW):  # keep the mark on the last sentence of the row
            if parts:
                parts[-1] += f" {layout.ROW}"
            elif units and not units[-1].endswith(layout.ROW):
                units[-1] += f" {layout.ROW}"
        units += parts
    return units


def fingerprint(units: list[str]) -> str:
    joined = "\n".join(sorted(layout.plain(u) for u in units)).encode()
    return hashlib.sha256(joined).hexdigest()[:16]


def extract_meta(text: str) -> dict[str, str | None]:
    """Policy dates as printed in the header block. None means none is stated there.

    Only the header (and Aetna-style "Policy History" footer) is read: the body is
    full of old dates from revision tables, and the first match there is usually
    years stale.
    """
    flat = layout.plain(text)
    meta: dict[str, str | None] = {"effective": None, "last_review": None, "next_review": None}
    windows = [flat[:_HEADER_CHARS]]
    history = flat.rfind("Policy History Last Review")
    if history != -1:
        windows.append(flat[history : history + 200])
    for window in windows:
        waiting: list[tuple[str, int]] = []
        for token in _META_TOKEN.finditer(window):
            kind = token.lastgroup
            if kind != "date":
                waiting.append((kind, token.end()))
                continue
            waiting = [(k, end) for k, end in waiting if token.start() - end <= _LABEL_REACH]
            if waiting:
                label, _ = waiting.pop(0)
                if label in meta and meta[label] is None:
                    meta[label] = token.group("date")
    return meta


_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def parse_date(printed: str | None) -> tuple[int, int, int] | None:
    """A printed date as (year, month, day) for ordering. Day is 0 when not printed."""
    if not printed:
        return None
    numeric = re.fullmatch(r"(\d{1,2})/(?:(\d{1,2})/)?(\d{2,4})", printed.strip())
    if numeric:
        month, day, year = int(numeric[1]), int(numeric[2] or 0), int(numeric[3])
    else:
        named = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),\s+(\d{4})", printed.strip())
        if not named or named[1].lower() not in _MONTHS:
            return None
        month, day, year = _MONTHS.index(named[1].lower()) + 1, int(named[2]), int(named[3])
    if year < 100:
        year += 2000
    return (year, month, day) if 1 <= month <= 12 and day <= 31 else None


def version_date(before: dict, after: dict) -> tuple[str, str] | None:
    """The printed date that tells two versions apart: (label, date as printed).

    The effective date is preferred, but some insurers print the original
    effective date on every version; a date that did not change says nothing
    about when this version arrived, so fall back to the review date.
    """
    for key, label in (("effective", "effective"), ("last_review", "last reviewed")):
        if after.get(key) and after[key] != before.get(key) and parse_date(after[key]):
            return label, after[key]
    return None


def looks_like_policy(text: str, previous_length: int | None = None) -> tuple[bool, str]:
    """Guard against error pages and login walls served with a 200 status.

    Without this, a moved file would read as "the whole policy was deleted".
    """
    flat = layout.plain(text)
    if len(flat) < 2000:
        return False, f"only {len(flat)} characters of text"
    if len(TOPIC.findall(flat)) < 5:
        return False, "does not mention the topic"
    if previous_length and len(flat) < previous_length * 0.4:
        return False, f"shrank from {previous_length} to {len(flat)} characters"
    return True, ""


def classify_unit(unit: str) -> str:
    if _CODE_START.match(unit) or _CODE_TABLE.search(unit) or len(_CODE_TOKEN.findall(unit)) >= 2:
        return "codes"
    if _BOILERPLATE.search(unit):
        return "dates"
    if _REFERENCE.search(unit):
        return "references"
    # "Last reviewed 09/08/2026" is a date line. "Age 18 or older" is short too, but it is a rule.
    bare = re.sub(r"[\d\W_]+", " ", re.sub(DATE, "", unit)).strip()
    dated, worded = re.search(DATE, unit), _DATE_WORDS.search(unit)
    if not bare:
        return "dates"
    if not _RULE_WORDS.search(unit) and ((dated or worded) and len(bare) < 25 or dated and worded and len(bare) < 80):
        return "dates"
    return "criteria"
