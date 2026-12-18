"""Which section of a policy a sentence sits in.

Policies carry long evidence reviews, code tables, reference lists and revision
logs around a short block of coverage criteria. Only edits to the criteria
should be reported as coverage wording.
"""

from __future__ import annotations

import re

# Section headings, by the kind of text that follows them. Within a group, longer
# names come first so "Policy History" is not read as "Policy". Text before any
# known heading, and text in a policy whose headings are not recognized, counts
# as criteria: the filter may over-report coverage wording but must not hide it.
_ZONES = {
    "history": (
        r"Policy History/Revision Information|Policy History|Revision History|Revision Details"
        r"|Reviews, Revisions, and Approvals|Revision Log|Document History|Summary of Changes"
        r"|Medical Policy Committee Revision History|Policy Revision History|History"
    ),
    "boilerplate": r"Instructions for Use|Important Reminder|Disclaimer|Clinical Policy Bulletin Notes",
    "references": r"References|Reference List|Bibliography|Websites for Additional Information",
    "codes": (
        r"Applicable Codes|Coding Information|Coding Implications"
        r"|CPT Codes / HCPCS Codes / ICD-10 Codes|Applicable CPT / HCPCS / ICD-10 Codes"
        r"|Billing Guidelines and Coding|Coding Associated With|Applicable Code\(s\)|Coding"
    ),
    "background": (
        r"General Background|Background|Clinical Evidence|Summary of Evidence|Evidence Review"
        r"|Discussion/General Information|Description of Services|Description|Rationale|Definitions"
        r"|Overview|Practice Guidelines and Position Statements|U\.S\. Food and Drug Administration"
        r"|Health Equity Considerations|Medicare Coverage Determinations|Regulatory Status"
        r"|Scientific Background|Benefit Application"
    ),
    "criteria": (
        r"Clinical Criteria|Policy/ ?Coverage|Coverage Determination|Coverage Guidance|Covered Procedures"
        r"|Covered Surgical Treatments|Common Medically Necessary Procedures|Clinical Coverage Criteria"
        r"|Coverage Rationale|Coverage Policy|Coverage Criteria|Medical Necessity|Policy Statement"
        r"|Clinical Indications|Position Statement|Policy/Criteria|Policy Criteria|Policy Guidelines"
        r"|Medical Necessity Review|Application to Products|Policy(?! Statements? (?:are|is)\b)"
        r"|Benefit Considerations|Documentation Requirements|Not Medically Necessary|Exclusions"
        r"|Limitations|Criteria|Indications|Scope of Policy"
        r"|Experimental, Investigational, or Unproven"
    ),
}
# A heading opens a sentence unit and is followed by a capitalized word, not by
# running prose: "Coding update:" is a remark, "Coding Code Description" a heading.
# Some insurers print headings in capitals, so each name also matches upper-cased.
def _either_case(names: str) -> str:
    return names + "|" + re.sub(r"\(\?!.*?\\b\)", "", names).upper().replace("\\(S\\)", r"\(S\)")


HEADING = re.compile(
    r"^(?:[IVX]{1,4}\.\s+|\d{1,2}\.\s+)?(?:"
    + "|".join(f"(?P<{zone}>{_either_case(names)})" for zone, names in _ZONES.items())
    + r")(?=:?(?:$|\s+[A-Z(\d\u2022\u201c]))"
)
_ANY_HEADING = re.compile(r"\b(?=[A-Z])(?i:" + "|".join(_either_case(names) for names in _ZONES.values()) + r")(?!\w)")
ZONE_KIND = {
    "criteria": "criteria",
    "background": "background",
    "codes": "codes",
    "references": "references",
    "history": "dates",
    "boilerplate": "dates",
}
# Only marks that do not occur in criteria. An author-name pattern was tried and
# matched lettered lists ("Clitoroplasty B."), which hid Anthem's criteria.
_CITATION = re.compile(r"\b(?:19|20)\d{2};\s*\d+|\bAccessed\b|\bPMID\b|\bdoi\b", re.I)
# Headings that end the tail: some insurers print documentation rules after the references.
_REOPEN = re.compile(r"^Documentation for Clinical Review\b")
# A history table whose heading is glued to the end of the previous line.
_INLINE_HISTORY = re.compile(r"\bPolicy History Date\b")
_TAIL = {"references", "history", "boilerplate"}


# An opening "Description" runs until the coverage rules start. Insurers head those rules in
# many ways, so the first sentence that states coverage also ends the description.
_INTRODUCTION = re.compile(r"^\W*(?:[IVX\d]+\.\s+)?(?:Description|Overview)\b", re.I)
_STATES_COVERAGE = re.compile(
    r"It is the policy of|\bPolicy/Criteria\b|(?-i:\bPOLICY (?=[A-Z]))|\bCoverage Criteria\b|\bCovered Procedures\b"
    r"|\bmedically necessary (?:when|if|for|procedures)\b|\bconsidered (?:not )?medically necessary\b"
    r"|\bcriteria (?:listed )?(?:below )?(?:are|is|must be) met\b|\b(?:is|are) (?:not )?(?:a )?covered\b|\bcoverage eligibility\b",
    re.I,
)


def zones(units: list[str]) -> list[str]:
    """The section each unit sits in, in document order."""
    current, out, recent = "criteria", [], []
    introduction = False
    top = len(units) if len(units) >= 40 else 0
    for at, unit in enumerate(units):
        match = HEADING.match(unit)
        # Near the top, "Coding / Document History / References" is a contents menu, and a
        # disclaimer is followed by the policy itself. Neither may swallow what comes after.
        if match and at < top * 0.1 and len(unit.split()) <= 10 and len(_ANY_HEADING.findall(unit)) >= 2:
            match = None
        if match and match.lastgroup in _TAIL and at < top * 0.25:
            match = None
        # Reference lists quote titles like "Policy Statement", so once the tail of
        # the document is reached only another tail heading can end it.
        if match and (current not in _TAIL or match.lastgroup in _TAIL):
            current = match.lastgroup
            # "Definitions" straight after a description is still introduction.
            introduction = bool(_INTRODUCTION.match(unit)) or (introduction and current == "background")
        elif introduction and current == "background" and _STATES_COVERAGE.search(unit):
            current, introduction = "criteria", False
        elif _REOPEN.match(unit):
            current, recent = "criteria", []
        elif _INLINE_HISTORY.search(unit):
            current = "history"
        # A reference list with no heading: most of the last few units are citations.
        recent = (recent + [bool(_CITATION.search(unit))])[-8:]
        if current not in _TAIL and sum(recent) >= 5:
            current = "references"
        out.append(current)
    return _unheaded_tables(units, out)


_CODE = re.compile(r"^\W*(?:\d{5}|\d{4}[A-Z]|[A-Z]\d{4}|[A-Z]\d{2}\.[0-9A-Z]{1,4})\b|\b(?=[0-9A-Z]*[A-Z])\d[0-9A-HJ-NP-Z]{6}\b|^CPT codes?\b|\b(?:Percutaneous|Open|External)(?: Endoscopic)? Approach\b")
_LOG_ROW = re.compile(r"^\W*\d{1,2}/(?:\d{1,2}/)?\d{2,4}\b")
_RULE = re.compile(r"\b(?:must|not|only|covered|requir\w*|medically necessary|prior authorization|investigational)\b", re.I)


def _unheaded_tables(units: list[str], zoned: list[str]) -> list[str]:
    """Find billing-code tables and revision logs that have no heading this file knows.

    A sentence in the criteria that has mostly code rows (or dated rows) around
    it belongs to that table. One that reads as a rule stays where it was.
    """
    codes = [bool(_CODE.search(unit)) for unit in units]
    dated = [bool(_LOG_ROW.match(unit)) for unit in units]
    out = list(zoned)
    for at, zone in enumerate(zoned):
        if zone != "criteria":
            continue
        around = range(max(at - 4, 0), min(at + 5, len(units)))
        if dated[at] and sum(dated[i] for i in around) >= 3:
            out[at] = "history"
        elif not _RULE.search(units[at]) and sum(codes[i] for i in around) >= 4:
            out[at] = "codes"
    return out
