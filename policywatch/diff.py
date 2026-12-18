"""Word-level comparison of two versions of a policy.

Sentences are aligned first, then the words inside each changed stretch. That
finds a one-word edit ("is" to "is not") exactly, and lets text that only
moved or re-wrapped cancel out instead of reading as a deletion plus an
addition.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from difflib import SequenceMatcher

from . import core, layout, sections

KINDS = ("criteria", "background", "codes", "references", "dates", "other")
FOCUS_REACH = 35  # words either side of an edit searched for the topic, in a mixed document
# Narrower than core.TOPIC: "gender" alone also turns up in cancer and puberty criteria.
FOCUS = re.compile(
    r"transgender|trans(?:feminine|masculine)|dysphori|incongruen|"
    r"(?:gender|sex)[-\s]*(?:affirm|transition|identity|reassign|trait|diverse)|"
    r"pubert\w*[-\s]*(?:suppress|block)|pubertal\s+(?:hormon|suppress)",
    re.I,
)
CONTEXT_WORDS = 12
MAX_QUOTED_WORDS = 60  # per side of one edit; insurers mark these documents proprietary
MAX_STORED_EDITS = 40  # criteria edits kept per change
_WEIGHTY = frozenset(
    "not no never only unless except without and or all any both either must may should".split()
)
_NOT_COMPARED = re.compile(r"[^\w<>=\u2264\u2265%$+]|_")
_LIST_MARKER = re.compile(r"^(?:[oxX]|[ivxIVX]{1,4}[.)]|[A-Za-z][.)]|\d{1,2}[.)])$")
_BEFORE_AMOUNT = re.compile(
    r"^\W*(?:age|aged|ages|of|than|to|least|most|under|over|below|above|between|within|every|[<>=\u2264\u2265]+)$",
    re.I,
)
_CONNECTIVE = frozenset("and or all any both either".split())
_SMALL_PRINT = re.compile(r"operating subsidiaries|trademark|all rights reserved|copyright|Policy History Last Review|^Type of Revision|^Summary of Changes \| ", re.I)
_NEARBY = 80  # words
_RUN = 6  # words in a row that count as the same passage, moved
_DATE_TOKEN = re.compile(r"^\W*(?:\d{1,2}/(?:\d{1,2}/)?\d{4}|\d{1,4}[-/.]\d{1,2}(?:[-/.]\d{1,4})?|[\w.]*_[A-Z]{2,}|[A-Z]{2,}\d+\.[A-Z]{1,2}|[A-Z]*20\d{2}[A-Z]\d+[A-Z]{1,3}|(?:19|20)\d{2})\W*$")
_MONTH_TOKEN = re.compile(r"^\W*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\W*$", re.I)
_PRIVATE_USE = re.compile(r"[-]")


# Some policies name the clinicians who wrote them. Those people can be targets
# for harassment, so a name followed by a credential is never republished.
_CREDENTIAL = re.compile(
    r"^\W*(?:M\.?D|D\.?O|Ph\.?D|Psy\.?D|Pharm\.?D|R\.?Ph|N\.?P|A\.?R\.?N\.?P|D\.?N\.?P|R\.?N|B\.?S\.?N|M\.?S\.?N|"
    r"PA(?:-C)?|LCSW|LICSW|LMFT|LPC|FACS|FACOG|FAAP|MPH|MBA)\W*$"
)
_NAME_PART = re.compile(r"^[(]?(?:[A-Z][\w'\u2019.-]*|[a-z]{1,3}[A-Z][\w'\u2019-]+|de|del|van|von|la)[,)]*$")
NAME_REMOVED = "[name removed]"


def _hide_names(tokens: list[str]) -> None:
    """Blank out "Jane Q. Doe, MD" in place, leaving one marker per name."""
    for at in range(1, len(tokens)):
        if not _CREDENTIAL.match(tokens[at]) or not tokens[at - 1].endswith(","):
            continue
        first = at
        while (
            first > 0
            and at - first < 4
            and _NAME_PART.match(tokens[first - 1])
            and not re.fullmatch(r"\W*[A-Z]{2,3}\W*", tokens[first - 1])
        ):
            if _CREDENTIAL.match(tokens[first - 1]) or (first < at and tokens[first - 1].endswith((",", ")"))):
                break
            first -= 1
        # One word, or a run of capitals, is not a person: "CA, CO, DC, MD" is a list of states.
        if at - first >= 2:
            tokens[first] = NAME_REMOVED
            for spot in range(first + 1, at):
                tokens[spot] = ""


def _is_amount(token: str, said: list[str]) -> bool:
    """Whether "18." or "18)" ends a phrase ("under the age of 18.") rather than numbering a list."""
    if not token[:1].isdigit() or not said:
        return False
    if token.endswith(")"):
        recent = " ".join(said[-8:])
        return recent.count("(") > recent.count(")")
    return bool(_BEFORE_AMOUNT.search(said[-1]))


class Words:
    """A document as a flat run of words, each remembering its sentence."""

    def __init__(self, units: list[str]):
        self.units = [layout.plain(unit) for unit in units]
        self.zones = sections.zones(self.units)
        self.rows: list[int] = [0]  # word indexes where text stops running on: the edge of a table row
        self.cells: set[int] = set()  # word indexes that open a new cell in a row
        self.keys: list[str] = []
        self.shown: list[str] = []
        self.unit_of: list[int] = []
        self.start = []  # first word index of each unit
        for index, unit in enumerate(units):
            self.start.append(len(self.keys))
            said: list[str] = []  # this sentence so far
            for token in unit.split():
                if token == layout.ROW:
                    if self.rows[-1] != len(self.keys):
                        self.rows.append(len(self.keys))
                    continue
                if token == layout.CELL:
                    self.cells.add(len(self.keys))
                    continue
                # Compare on letters, digits and comparison signs only, so that
                # hyphenation, bullets and footnote marks never read as edits.
                if _LIST_MARKER.match(token) and not _is_amount(token, said):
                    continue  # "o", "vi.", "A." come and go as a PDF list re-flows
                said.append(token)
                key = _NOT_COMPARED.sub("", token.lower())
                if key:
                    self.keys.append(key)
                    self.shown.append(_PRIVATE_USE.sub("•", token))
                    self.unit_of.append(index)
        self.start.append(len(self.keys))
        self._joined: str | None = None
        _hide_names(self.shown)

    def text(self, lo: int, hi: int) -> str:
        out = []
        for at in range(max(lo, 0), min(max(hi, 0), len(self.shown))):
            if at in self.cells and at > lo:
                out.append("|")
            if self.shown[at]:
                out.append(self.shown[at])
        return " ".join(out)

    def has(self, keys: list[str]) -> bool:
        """Whether these words appear in this document, in this order and unbroken."""
        if self._joined is None:
            self._joined = f" {' '.join(self.keys)} "
        return f" {' '.join(keys)} " in self._joined

    def row(self, word: int) -> tuple[int, int]:
        """The stretch of running text (a table row, or the text between tables) that holds a word."""
        at = bisect_right(self.rows, word)
        return self.rows[at - 1], self.rows[at] if at < len(self.rows) else len(self.keys)

    def label(self, word: int) -> str:
        """The first cell of the table row a word is in, when it is short enough to be a label."""
        start, end = self.row(word)
        first = next((i for i in range(start + 1, min(start + 11, end)) if i in self.cells), None)
        label = self.text(start, first) if first is not None and first <= word else ""
        if sections.HEADING.fullmatch(label.rstrip(": ")):
            return ""
        return label if label[:1].isupper() or label[:1].isdigit() else ""  # else it is cut off by a page break

    def kind_at(self, word: int) -> tuple[str, str]:
        """(kind, zone) of the sentence holding this word."""
        unit = self.unit_of[min(word, len(self.unit_of) - 1)]
        zone = self.zones[unit]
        kind = core.classify_unit(self.units[unit])
        return (sections.ZONE_KIND[zone] if kind == "criteria" else kind), zone


def _raw_edits(old: Words, new: Words) -> list[list[int]]:
    """Edits as [a1, a2, b1, b2, block]: old words a1:a2 became new words b1:b2."""
    edits = []
    by_unit = SequenceMatcher(None, old.units, new.units, autojunk=False)
    for block, (tag, i1, i2, j1, j2) in enumerate(by_unit.get_opcodes()):
        if tag == "equal":
            continue
        a_lo, a_hi = old.start[i1], old.start[i2]
        b_lo, b_hi = new.start[j1], new.start[j2]
        by_word = SequenceMatcher(None, old.keys[a_lo:a_hi], new.keys[b_lo:b_hi], autojunk=False)
        for sub, a1, a2, b1, b2 in by_word.get_opcodes():
            if sub != "equal":
                edits.append([a_lo + a1, a_lo + a2, b_lo + b1, b_lo + b2, block])
    return edits


def _cancel_layout(edits: list[list[int]], old: Words, new: Words) -> list[list[int]]:
    """Drop edits that are the same words in a different arrangement."""
    # Hyphenation and spacing: "salpingo- oophorectomy" against "salpingooophorectomy".
    edits = [e for e in edits if "".join(old.keys[e[0] : e[1]]) != "".join(new.keys[e[2] : e[3]])]

    # A table that re-wrapped: within one stretch, the same words in another order.
    removed_in: dict[int, Counter] = {}
    added_in: dict[int, Counter] = {}
    for a1, a2, b1, b2, block in edits:
        removed_in.setdefault(block, Counter()).update(old.keys[a1:a2])
        added_in.setdefault(block, Counter()).update(new.keys[b1:b2])
    edits = [e for e in edits if removed_in[e[4]] != added_in[e[4]]]

    # A table that partly re-wrapped: an edit whose words all reappear on the
    # other side of the same stretch. Short edits made of words that carry the
    # meaning of a rule ("not", "or", a number) are never cancelled this way.
    spare_added = {b: removed_in[b] & added_in[b] for b in added_in}
    spare_removed = {b: Counter(c) for b, c in spare_added.items()}
    kept = []
    for edit in edits:
        gone = Counter(old.keys[edit[0] : edit[1]])
        came = Counter(new.keys[edit[2] : edit[3]])
        words = list(gone) + list(came)
        weighty = sum(gone.values()) + sum(came.values()) <= 2 and any(
            w in _WEIGHTY or w[:1].isdigit() for w in words
        )
        block = edit[4]
        if not weighty and not gone - spare_added[block] and not came - spare_removed[block]:
            spare_added[block] -= gone
            spare_removed[block] -= came
            continue
        kept.append(edit)
    edits = kept

    # A connective ("OR" at the end of a list line) that moved a short way: the
    # same word removed and added within a few lines of each other. Words that
    # can flip a rule on their own ("not", "only", numbers) are never paired.
    lone_out = [e for e in edits if e[1] - e[0] == 1 and e[3] == e[2] and old.keys[e[0]] in _CONNECTIVE]
    lone_in = [e for e in edits if e[3] - e[2] == 1 and e[1] == e[0] and new.keys[e[2]] in _CONNECTIVE]
    paired: set[int] = set()
    for out in lone_out:
        for back in lone_in:
            if (
                id(back) not in paired
                and back[4] == out[4]
                and new.keys[back[2]] == old.keys[out[0]]
                and abs(back[2] - out[2]) <= _NEARBY
            ):
                paired.update((id(out), id(back)))
                break
    edits = [e for e in edits if id(e) not in paired]

    return _cancel_exact(edits, old, new)


def _cancel_exact(edits: list[list[int]], old: Words, new: Words) -> list[list[int]]:
    """Drop edits whose exact words were removed in one place and added in another."""
    def movable(keys: list[str]) -> bool:
        # Three words or more, or one long reference number such as "8.03.505".
        if len(keys) == 2:  # a short heading, as long as neither word can carry a rule
            return not any(k in _WEIGHTY or k[:1].isdigit() for k in keys) and len(keys[0] + keys[1]) >= 10
        return len(keys) >= 3 or (len(keys) == 1 and len(keys[0]) >= 6 and keys[0].isdigit())

    removed = Counter(tuple(old.keys[e[0] : e[1]]) for e in edits if movable(old.keys[e[0] : e[1]]))
    added = Counter(tuple(new.keys[e[2] : e[3]]) for e in edits if movable(new.keys[e[2] : e[3]]))
    moved = removed & added
    kept = []
    for a1, a2, b1, b2, block in edits:
        if moved[tuple(old.keys[a1:a2])] > 0:
            a2 = a1
        if moved[tuple(new.keys[b1:b2])] > 0:
            b2 = b1
        if a2 > a1 or b2 > b1:
            kept.append([a1, a2, b1, b2, block])
    return kept


def _join_neighbors(edits: list[list[int]], gap: int = 3) -> list[list[int]]:
    """Read edits a few unchanged words apart as one: "18 years of age" to "aged 18 years"."""
    joined: list[list[int]] = []
    for edit in sorted(edits, key=lambda e: (e[2], e[0])):
        last = joined[-1] if joined else None
        if (
            last
            and last[4] == edit[4]
            and 0 <= edit[0] - last[1] <= gap
            and edit[0] - last[1] == edit[2] - last[3]
        ):
            last[1], last[3] = edit[1], edit[3]
        else:
            joined.append(list(edit))
    return joined


def _only_dates(*texts: str) -> bool:
    """True for "(09-12-2023)" to "(02-13-2024)" or "Feb. 13," to "July 22,": never for "18" to "19"."""
    tokens = [t for text in texts for t in text.split()]
    stamped = [t for t in tokens if _DATE_TOKEN.match(t) or _MONTH_TOKEN.match(t)]
    rest = [t for t in tokens if t not in stamped]
    return bool(stamped) and all(re.fullmatch(r"\W*\d{1,2}\W*", t) for t in rest)


def _quote(doc: Words, lo: int, hi: int) -> str:
    if hi - lo <= MAX_QUOTED_WORDS:
        return doc.text(lo, hi)
    return f"{doc.text(lo, lo + MAX_QUOTED_WORDS)} … ({hi - lo - MAX_QUOTED_WORDS} more words)"


def _related(old_keys: list[str], new_keys: list[str]) -> bool:
    """Whether one text can be read as the replacement of the other."""
    if len(old_keys) <= 6 and len(new_keys) <= 6:
        return True
    gone, came = set(old_keys) - _WEIGHTY, set(new_keys) - _WEIGHTY
    return len(gone & came) >= 0.3 * max(min(len(gone), len(came)), 1)


def _split(edits: list[list[int]], old: Words, new: Words) -> list[list[int]]:
    """Separate what does not belong together.

    A removal and an addition that share nothing are two edits, not one
    replacement. No edit runs across the edge of a table row.
    """

    def pieces(doc: Words, lo: int, hi: int) -> list[tuple[int, int]]:
        cuts = [lo] + [r for r in doc.rows if lo < r < hi] + [hi]
        return list(zip(cuts, cuts[1:]))

    out = []
    for a1, a2, b1, b2, block in edits:
        gone, came = pieces(old, a1, a2) if a2 > a1 else [], pieces(new, b1, b2) if b2 > b1 else []
        if len(gone) == len(came) == 1 and _related(old.keys[a1:a2], new.keys[b1:b2]):
            out.append([a1, a2, b1, b2, block])
        else:
            out += [[lo, hi, b1, b1, block] for lo, hi in gone] + [[a2, a2, lo, hi, block] for lo, hi in came]
    return out


def _cancel_moved(edits: list[list[int]], old: Words, new: Words) -> list[list[int]]:
    """Drop text that only moved, keeping whatever changed inside it.

    A table that breaks across pages in a new place shifts whole passages. Any
    run of _RUN words or more that was removed in one place and added in
    another cancels out. So does a whole table row, such as a heading repeated
    at the top of each page, that still appears elsewhere in the other copy.
    """
    old_rows = {tuple(old.keys[a:b]) for a, b in zip(old.rows, old.rows[1:] + [len(old.keys)])}
    new_rows = {tuple(new.keys[a:b]) for a, b in zip(new.rows, new.rows[1:] + [len(new.keys)])}

    def repeated(doc: Words, lo: int, hi: int, rows: set) -> bool:
        return 0 < hi - lo <= 14 and doc.row(lo) == (lo, hi) and tuple(doc.keys[lo:hi]) in rows

    gone = [False] * len(old.keys)  # words that count as removed
    came = [False] * len(new.keys)
    for a1, a2, b1, b2, _ in edits:
        if not repeated(old, a1, a2, new_rows):
            gone[a1:a2] = [True] * (a2 - a1)
        if not repeated(new, b1, b2, old_rows):
            came[b1:b2] = [True] * (b2 - b1)
    places: dict[tuple, list[int]] = {}
    for at in range(len(came) - _RUN + 1):
        if all(came[at : at + _RUN]):
            places.setdefault(tuple(new.keys[at : at + _RUN]), []).append(at)
    at = 0
    while at <= len(gone) - _RUN:
        best, spot = 0, 0
        if all(gone[at : at + _RUN]):
            for start in places.get(tuple(old.keys[at : at + _RUN]), []):
                size = 0
                while (
                    at + size < len(gone)
                    and start + size < len(came)
                    and gone[at + size]
                    and came[start + size]
                    and old.keys[at + size] == new.keys[start + size]
                ):
                    size += 1
                if size > best:
                    best, spot = size, start
        if best >= _RUN:
            gone[at : at + best] = [False] * best
            came[spot : spot + best] = [False] * best
            at += best
        else:
            at += 1

    def left(flags: list[bool], lo: int, hi: int) -> list[tuple[int, int]]:
        runs, start = [], None
        for i in range(lo, hi + 1):
            if i < hi and flags[i]:
                start = i if start is None else start
            elif start is not None:
                runs.append((start, i))
                start = None
        return runs

    out = []
    for a1, a2, b1, b2, block in edits:
        if all(gone[a1:a2]) and all(came[b1:b2]):
            out.append([a1, a2, b1, b2, block])
            continue
        out += [[lo, hi, b1, b1, block] for lo, hi in left(gone, a1, a2)]
        out += [[a2, a2, lo, hi, block] for lo, hi in left(came, b1, b2)]
    return out


def _runs_on(last: list[int], edit: list[int], old: Words, new: Words) -> bool:
    """Whether the words between two edits are the same in both copies and few enough to show."""
    gap = edit[2] - last[3]
    return (
        1 <= gap <= CONTEXT_WORDS
        and edit[0] - last[1] == gap
        and old.keys[last[1] : edit[0]] == new.keys[last[3] : edit[2]]
        and not any(last[3] <= r <= edit[2] for r in new.rows)
        and not any(last[1] <= r <= edit[0] for r in old.rows)
    )


def _excerpt(group: list[list[int]], every: list[list[int]], old: Words, new: Words) -> dict:
    """Edits close together as one quotation.

    `parts` is a list of [mark, words]: "=" words are in both copies, "-" only
    in the older, "+" only in the newer. The surrounding words stop where
    another edit begins, so that nothing edited is ever shown as plain text.
    """
    parts = []
    for at, (a1, a2, b1, b2, _) in enumerate(group):
        if at:
            parts.append(["=", new.text(group[at - 1][3], b1)])
        if a2 > a1:
            parts.append(["-", _quote(old, a1, a2)])
        if b2 > b1:
            parts.append(["+", _quote(new, b1, b2)])
    # Words around the edit come from the copy that holds it.
    first, last = group[0], group[-1]
    in_new = any(e[3] > e[2] for e in group)
    doc, i = (new, 2) if in_new else (old, 0)
    lo, hi = first[i], last[i + 1]
    inside = {id(e) for e in group}
    others = [e for e in every if id(e) not in inside]
    start, end = doc.row(min(lo, len(doc.keys) - 1))
    floor = max([start, lo - CONTEXT_WORDS] + [e[i + 1] for e in others if e[i + 1] <= lo])
    ceiling = min([max(end, hi), hi + CONTEXT_WORDS] + [e[i] for e in others if e[i] >= hi])
    # Plain words must be in both copies, so drop any that the other copy lacks.
    other = old if in_new else new
    while floor < lo and not other.has(doc.keys[floor:lo]):
        floor += 1
    while ceiling > hi and not other.has(doc.keys[hi:ceiling]):
        ceiling -= 1
    if lo > floor:
        parts.insert(0, ["=", doc.text(floor, lo)])
    if ceiling > hi:
        parts.append(["=", doc.text(hi, ceiling)])
    label = doc.label(min(lo, len(doc.keys) - 1))
    return {"row": "" if floor <= start else label, "parts": [p for p in parts if p[1]], "edits": len(group)}


def _note(doc: Words, word: int) -> str:
    """The whole entry of the insurer's revision history that a new word belongs to."""
    lo, hi = doc.row(word)
    if hi - lo > MAX_QUOTED_WORDS:
        unit = doc.unit_of[word]
        lo, hi = max(lo, doc.start[unit]), min(hi, doc.start[unit + 1])
    return _quote(doc, lo, hi)


def said(excerpt: dict, mark: str) -> str:
    """All the words of one excerpt with a given mark."""
    return " ".join(text for kind, text in excerpt["parts"] if kind == mark)


def compare(old_units: list[str], new_units: list[str], mixed: bool = False) -> dict | None:
    """What changed between two versions. None when only the layout changed.

    `mixed` marks a document that covers other conditions as well (a drug
    policy with one gender dysphoria section). There, an edit to coverage
    wording counts only when the topic is named near it; the rest is "other".
    """
    old, new = Words(old_units), Words(new_units)
    edits = _join_neighbors(_cancel_layout(_raw_edits(old, new), old, new))
    edits = _cancel_exact(_cancel_moved(_split(edits, old, new), old, new), old, new)
    if not edits:
        return None
    counts = {kind: 0 for kind in KINDS}
    groups: list[list[list[int]]] = []
    notes: list[str] = []
    previous = None  # the edit just before, when it too was coverage wording
    for edit in edits:
        a1, a2, b1, b2, _ = edit
        if old.text(a1, a2) == new.text(b1, b2):
            continue  # only a withheld name differs
        # An addition is judged by where it lands; a pure deletion by where it was.
        kind, zone = new.kind_at(b1) if b2 > b1 else old.kind_at(a1)
        if kind == "criteria" and _only_dates(old.text(a1, a2), new.text(b1, b2)):
            kind = "dates"
        if kind == "criteria" and mixed:
            doc, lo, hi = (new, b1, b2) if b2 > b1 else (old, a1, a2)
            top, bottom = doc.row(lo)
            if not FOCUS.search(doc.text(max(top, lo - FOCUS_REACH), min(max(bottom, hi), hi + FOCUS_REACH))):
                kind = "other"
        counts[kind] += 1
        if kind == "criteria":
            if previous and len(groups[-1]) < 8 and _runs_on(previous, edit, old, new):
                groups[-1].append(edit)
            else:
                groups.append([edit])
        elif zone == "history" and b2 > b1 and len(notes) < 3:
            note = _note(new, b1)
            if len(re.findall(r"[A-Za-z]{3,}", note)) >= 5 and note not in notes and not _SMALL_PRINT.search(note):
                notes.append(note)
        previous = edit if kind == "criteria" else None
    shown = [_excerpt(group, edits, old, new) for group in groups]
    if mixed:  # excerpts that name the topic in the edit itself come first; the rest keep document order
        shown.sort(key=lambda e: not FOCUS.search(f"{said(e, '-')} {said(e, '+')}"))
    kind = next(k for k in KINDS if counts[k])
    return {"kind": kind, "counts": counts, "edits": shown[:MAX_STORED_EDITS], "notes": notes}
