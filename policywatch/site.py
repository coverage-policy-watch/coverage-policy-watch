"""The website: plain files written from data/*.json. No server, no tracking."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from html import escape
from pathlib import Path
from urllib.parse import quote

from . import core

ASSETS = Path(__file__).resolve().parent / "assets"
KIND_LABEL = {
    "criteria": "coverage wording",
    "background": "background text",
    "codes": "billing codes",
    "references": "references",
    "dates": "dates and boilerplate",
    "other": "other conditions",
}
TOPIC_LABEL = {"surgery": "Surgery and procedures", "hormones": "Hormones and puberty suppression"}
STALE_DAYS = 3
FEED_SHOWN = 2  # edits shown per change in a list; the change's own page shows all
THP = "https://transequality.org/trans-health-project"


# ---------- small helpers ----------

def _day(stamp: str | None) -> str:
    if not stamp:
        return "not known"
    date = dt.datetime.strptime(stamp[:8], "%Y%m%d")
    return f"{date:%b} {date.day}, {date.year}"


def _iso(stamp: str) -> str:
    return dt.datetime.strptime(stamp[:14].ljust(14, "0"), "%Y%m%d%H%M%S").strftime("%Y-%m-%dT%H:%M:%SZ")


def when(change: dict) -> tuple[int, int, int]:
    if change.get("version_date"):
        return core.parse_date(change["version_date"][1])
    stamp = change["seen_ts"]
    return (int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]))


LONG_GAP_DAYS = 180


def long_gap(change: dict) -> bool:
    """Whether the two copies are so far apart that versions in between may be missing."""
    before, after = (dt.datetime.strptime(change[k][:8], "%Y%m%d") for k in ("previous_ts", "seen_ts"))
    return (after - before).days > LONG_GAP_DAYS


def _month(stamp: str) -> str:
    return f"{dt.datetime.strptime(stamp[:8], '%Y%m%d'):%B %Y}"


def dated(change: dict) -> str:
    """When the change was made, as closely as the copies and the insurer's own dates allow."""
    if long_gap(change):
        return f"Between {_month(change['previous_ts'])} and {_month(change['seen_ts'])}"
    if change.get("version_date"):
        label, printed = change["version_date"]
        return f"{'Effective' if label == 'effective' else 'Last reviewed'} {printed}"
    if change["previous_ts"][:8] == change["seen_ts"][:8]:
        return f"Changed on {_day(change['seen_ts'])}"
    return f"Changed between {_day(change['previous_ts'])} and {_day(change['seen_ts'])}"


def counts_line(change: dict) -> str:
    parts = [
        f"{n} {'edit' if n == 1 else 'edits'} to {KIND_LABEL[kind]}"
        for kind, n in change["counts"].items()
        if n
    ]
    return ", ".join(parts) if parts else "no edits recorded"


def archive_link(url: str, stamp: str) -> str:
    return f"https://web.archive.org/web/{stamp}/{url}"


def is_stale(policy: dict, now: dt.datetime) -> bool:
    last = policy.get("last_ok_ts")
    if not last:
        return True
    read = dt.datetime.strptime(last, "%Y%m%d%H%M%S").replace(tzinfo=dt.timezone.utc)
    return now - read > dt.timedelta(days=STALE_DAYS)


# ---------- fragments ----------

def redline(edit: dict) -> str:
    """One excerpt as marked-up text: struck words removed, underlined words added."""
    tags = {
        "=": "{}",
        "-": '<del><span class="vh">Removed: </span>{}<span class="vh"> (end of removed words)</span></del>',
        "+": '<ins><span class="vh">Added: </span>{}<span class="vh"> (end of added words)</span></ins>',
    }
    row = f'<span class="row">In the table row \u201c{escape(edit["row"])}\u201d</span> ' if edit.get("row") else ""
    words = " ".join(tags[mark].format(escape(text)) for mark, text in edit["parts"])
    return f'<p class="redline">{row}…{words}…</p>'


def review_label(review: dict | None) -> str:
    """How far a change has been checked. Never claims a person when there was none."""
    if not review:
        return "Found by software, not checked further"
    if review.get("by") == "person":
        return "Read by a person against both copies"
    return "Key phrase confirmed in one copy and missing from the other by a second software check. Summary written with AI, not yet read by a person."


def whole_notes(change: dict) -> list[str]:
    """The insurer's own notes that read as a full statement about this care, without table dates."""
    kept = []
    for note in change["notes"]:
        cells = [cell.strip() for cell in note.split("|")]
        cells = [c for c in cells if not re.fullmatch(r"[\d/]+|(?:annual|focused|selected) (?:review|revision)", c, re.I)]
        text = " ".join(cells)
        found = _NOTE_START.search(text)
        if not found or text.endswith(":") or len(text.split()) > 90 or re.search(r"\d/\d{4} \d+/\d+/\d{4} \w", text):
            continue
        text = _NOTE_TAIL.sub("", text[found.start():]).strip()
        other = _OTHER_CONDITION.search(text) and not re.search(r"gender|transgender", text, re.I)
        if len(text.split()) >= 5 and not other and not _NOTE_ROUTINE.match(text) and text not in kept:
            kept.append(text)
    return kept


_NOTE_START = re.compile(
    r"(?:(?<=^)|(?<=Summary of Changes )|(?<=Application )|(?<=Template Update ))"
    r"(?:Added|Updated|Removed|Revised|Clarified|Created|Policy updated|No \w+(?: \w+)? (?:statement )?changes)\b"
)
_NOTE_TAIL = re.compile(
    r"(?:\s+(?:Supporting Information|Coverage Rationale|Covered Benefits|Criteria for Adolescents|Template Update"
    r"|Application Individual Exchange.*|Medical Records Documentation Used.*|Archived previous policy version.*))+$"
)
_NOTE_ROUTINE = re.compile(r"Archived previous|Modified font|Updated (?:Clinical Evidence|References)|\w+ reference link", re.I)
_OTHER_CONDITION = re.compile(r"precocious|endometriosis|hypogonadism|testicular hypofunction", re.I)

_MENTIONS = {
    "surgery": re.compile(
        r"surg|plasty|plasties|ectom|mastopexy|(?:breast|chest|penile|testicular|cheek|chin) implant|augment|graft|electrolysis|hair removal|liposuction|facial|contouring|voice", re.I
    ),
    "hormones": re.compile(
        r"hormon|testosterone|estrogen|estradiol|pubert|gonadotropin|gnrh|leuprol|lupron|supprelin|histrelin|triptorelin"
        r"|fensolvi|eligard|androgen|spironolactone", re.I
    ),
}


def mentions(change: dict) -> list[str]:
    """Kinds of care named in the words that were added or removed. Says nothing about effect."""
    words = " ".join(text for edit in change["edits"] for mark, text in edit["parts"] if mark != "=")
    return [topic for topic, pattern in _MENTIONS.items() if pattern.search(words)]


def topics(change: dict) -> list[str]:
    """What a change is filed under: the policy's own subject, and any other care its changed words name."""
    own = _TOPIC_OF.get(change["id"], "surgery")
    return [own] + [topic for topic in mentions(change) if topic != own]


# Everyday names for care, and the words insurers print for it. Used two ways:
# a search for the everyday words also finds the printed ones (F1), and the
# names label what a change mentions (F2). A match says the words are there,
# never that the care is covered.
CARE_TERMS = [
    ("top surgery", "top surgery chest surgery",
     r"mastectom|chest (?:reconstruction|masculiniz|wall contour)|reduction mamm|breast reduction"),
    ("breast augmentation", "breast augmentation breast implants top surgery",
     r"augmentation mamm|breast augmentation|breast implant|mammaplasty"),
    ("bottom surgery", "bottom surgery genital surgery",
     r"vaginoplast|phalloplast|metoidioplast|vulvoplast|scrotoplast|orchiectom|penectom|vaginectom|clitoroplast"
     r"|labiaplast|urethroplast|genital (?:surgery|reconstruction)"),
    ("hysterectomy", "hysterectomy", r"hysterectom|oophorectom"),
    ("facial surgery", "facial feminization ffs face surgery facial surgery",
     r"facial|rhinoplast|genioplast|mentoplast|forehead|brow lift|cheek|mandib|malar|blepharoplast"),
    ("tracheal shave", "tracheal shave adam s apple", r"chondrolaryngoplast|thyroid cartilage|tracheal shav"),
    ("voice surgery", "voice surgery voice feminization", r"glottoplast|laryngoplast|voice (?:surgery|modification|feminiz)|vocal (?:cord|fold)"),
    ("hair removal", "hair removal laser electrolysis", r"electrolysis|hair removal|laser hair"),
    ("puberty blockers", "puberty blockers blockers",
     r"pubert|gnrh|gonadotropin[- ]releasing|leuprol|lupron|triptorelin|triptodur|histrelin|supprelin|fensolvi|eligard|goserelin|zoladex"),
    ("testosterone", "testosterone hrt hormone therapy androgel depo-testosterone xyosted", r"testosterone"),
    ("estrogen", "estrogen estradiol hrt hormone therapy estrace", r"estrogen|estradiol"),
    ("anti-androgens", "anti-androgens anti androgens spironolactone spiro", r"spironolactone|anti-?androgen|bicalutamide|finasteride"),
]
_CARE = [(name, words, re.compile(pattern, re.I)) for name, words, pattern in CARE_TERMS]

_STATES = (
    "Alabama Alaska Arizona Arkansas California Colorado Connecticut Delaware Florida Georgia Hawaii Idaho Illinois Indiana "
    "Iowa Kansas Kentucky Louisiana Maine Maryland Massachusetts Michigan Minnesota Mississippi Missouri Montana Nebraska "
    "Nevada Ohio Oklahoma Oregon Pennsylvania Tennessee Texas Utah Vermont Virginia Washington Wisconsin Wyoming"
).split() + ["New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Rhode Island",
             "South Carolina", "South Dakota", "West Virginia", "District of Columbia"]
_STATE = re.compile(r"\b(" + "|".join(sorted(_STATES, key=len, reverse=True)) + r")\b")
# Labels a reader filters by. Each says only that the changed words mention it.
MENTION_LABELS = {
    "age": ("age or minors", re.compile(
        r"\bunder (?:the )?(?:age (?:of )?)?1[0-9]\b|\byounger than 1[0-9]\b|\b1[0-9] years\b|\bage (?:of )?1[0-9]\b|\baged? 1[0-9]\b"
        r"|\bminors?\b|adolescen|pediatric|\bchildren\b|\byouth\b", re.I)),
    "letters": ("letters or assessments", re.compile(
        r"\bletters?\b|\breferral|mental health (?:professional|provider|clinician)|psychiatr|psycholog|qualified health"
        r"|\bassessment\b|\bevaluation\b", re.I)),
    "state": ("a state", _STATE),
}


def _changed_words(change: dict) -> str:
    return " ".join(text for edit in change["edits"] for mark, text in edit["parts"] if mark != "=")


def mention_labels(change: dict) -> list[tuple[str, str]]:
    """(slug, words) for what the added or removed words mention. Never says what a change does."""
    words = _changed_words(change)
    found = []
    for slug, (label, pattern) in MENTION_LABELS.items():
        hits = pattern.findall(words)
        if not hits:
            continue
        if slug == "state":
            states = list(dict.fromkeys(hits))
            found.append((slug, _and(states) if len(states) <= 3 else f"{len(states)} states"))
        else:
            found.append((slug, label))
    found += [(re.sub(r"[^a-z]+", "-", name), name) for name, _, pattern in _CARE if pattern.search(words)]
    return found


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def mentions_line(change: dict) -> str:
    labels = [label for _, label in mention_labels(change)]
    return f" The changed words mention: {'; '.join(labels)}." if labels else ""


def change_item(change: dict, reviews: dict, root: str, heading: str = "h3", show_policy: bool = True) -> str:
    review = reviews.get(change["key"])
    link = f"{root}changes/{change['key']}/"
    name = (
        f'{escape(change["insurer"])} <span class="policy-name">{escape(change["title"])}</span>'
        if show_policy
        else f"{KIND_LABEL[change['kind']].capitalize()} changed"
    )
    body = []
    shown = 0
    if review:
        body.append(f'<p class="summary">{escape(review["summary"])}</p>')
        body.append(f'<p class="status checked">{review_label(review)}</p>')
    else:
        notes = whole_notes(change)
        if notes:
            body.append(f'<p class="said"><span class="who">From the insurer\'s own notes</span> {escape(notes[0])}</p>')
        shown = min(len(change["edits"]), 1 if notes else FEED_SHOWN)
        body += [redline(edit) for edit in change["edits"][:shown]]
    total = len(change["edits"])
    if total > shown:
        more = f"See all {total} quoted passages" if total > 1 else "See the quoted passage"
    elif total:
        more = "Open this change"
    else:
        more = "Nothing is quoted. See where to find the edits"
    body.append(f'<p class="more"><a href="{link}">{more}</a></p>')
    body.append(f'<p class="tally">{escape(counts_line(change)).capitalize()}.{escape(mentions_line(change))}</p>')
    return (
        f'<article class="change" data-insurer="{escape(_company(change["insurer"]))}" data-kind="{change["kind"]}" '
        f'data-checked="{"yes" if review else "no"}" data-year="{when(change)[0]}" '
        f'data-topic="{" ".join(topics(change))}" data-mentions="{" ".join(dict.fromkeys(s for s, _ in mention_labels(change)))}" '
        f'data-key="{change["key"]}">'
        f'<p class="when">{escape(dated(change))}</p>'
        f'<div class="what"><{heading}><a href="{link}">{name}</a></{heading}>{"".join(body)}</div>'
        "</article>"
    )


_TOPIC_OF: dict[str, str] = {}  # policy id -> topic, filled in by write()


def search_index(changes, reviews) -> dict[str, str]:
    """What the search box looks through: names, summaries, quoted excerpts and insurer notes."""
    index = {}
    for change in changes:
        words = [change["insurer"], change["title"], (reviews.get(change["key"]) or {}).get("summary", "")]
        for edit in change["edits"]:
            words += [edit.get("row", "")] + [text for _, text in edit["parts"]]
        text = " ".join(words + change["notes"])
        # Everyday words find the printed ones: "top surgery" finds "mastectomy".
        words.append(" | ".join(everyday for _, everyday, pattern in _CARE if pattern.search(text)))
        index[change["key"]] = re.sub(r"\s+", " ", " ".join(words + change["notes"])).lower()
    return index


def _topic(policy: dict) -> str:
    return policy.get("topic", "surgery")


def _date_of(change: dict) -> dt.date:
    year, month, day = when(change)
    return dt.date(year, month, day or 15)


def _company(insurer: str) -> str:
    """The insurer without its plan or state in brackets, with the longest name shortened."""
    name = re.sub(r"\s*\([^)]*\)$", "", insurer)
    return re.sub(r"Blue ?Cross (?:and |& )?Blue ?Shield", "BCBS", name)


def _slug(name: str) -> str:
    return "insurer-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# Other names and places people type. A national insurer is not listed by state.
_ALIASES = {
    "Anthem": "elevance blue cross",
    "UnitedHealthcare": "united health care uhc oxford",
    "BCBS of Michigan": "bcbsm",
    "BCBS of Massachusetts": "bcbsma",
    "BCBS of North Carolina": "bcbsnc blue nc",
    "HCSC": "bcbsil bcbstx bcbsmt bcbsnm bcbsok",
    "Capital Blue Cross": "pennsylvania",
    "Centene": "ambetter texas",
    "EmblemHealth": "new york",
    "Excellus BCBS": "new york",
    "Fallon Health": "massachusetts",
    "Geisinger": "pennsylvania",
    "Kaiser Permanente Mid-Atlantic States": "maryland virginia washington dc",
    "Kaiser Permanente Northwest": "oregon washington",
    "Mass General Brigham Health Plan": "massachusetts mgb",
    "Medica": "minnesota",
    "Medical Mutual": "ohio",
    "Point32Health": "massachusetts",
    "Premera Blue Cross": "washington alaska",
    "Presbyterian Health Plan": "new mexico",
    "Priority Health": "michigan",
    "Providence Health Plan": "oregon",
    "Regence": "oregon washington idaho utah blue cross blue shield",
    "Wellmark BCBS": "iowa south dakota",
    "WPS Health Insurance": "wisconsin",
}


def _find_words(company: str, names) -> str:
    """Everything a person might type for one insurer, as plain lower-case words."""
    text = " ".join([company, _ALIASES.get(company, ""), *names])
    if re.search(r"blue ?cross|bcbs", text, re.I):
        text += " bcbs blue cross blue shield bluecross blueshield"
    words = re.sub(r"[^a-z0-9]+", " ", text.lower()).split()
    return " ".join(dict.fromkeys(words))


def plan_type(policy: dict) -> str:
    """The kind of plan, only where the insurer's or policy's name says so."""
    name = f"{policy['insurer']} {policy['title']}"
    found = [label for label, pattern in (
        ("Medicaid", r"medicaid|medi-cal|community plan"), ("Medicare Advantage", r"medicare"), ("Commercial", r"commercial"),
    ) if re.search(pattern, name, re.I)]
    return " and ".join(found)


def find_box(label: str, hint: str, target: str, root: str) -> str:
    """A search box that narrows a list already on the page. Hidden until its script runs."""
    return (
        f'<form class="find" role="search" data-target="{target}" hidden><label for="find-q">{label}</label>'
        f'<input type="search" id="find-q" autocomplete="off" spellcheck="false" aria-describedby="find-hint">'
        f'<p id="find-hint" class="hint">{hint}</p><p class="found" role="status" aria-live="polite"></p></form>'
        f'<script src="{root}find.js" defer></script>'
    )


NEXT = """<section class="next" aria-labelledby="next-h"><h2 id="next-h">What to do next</h2>
<p><strong>A policy is not your plan.</strong> Your plan document decides what is covered. Some employer plans change this policy or do not use it.</p>
<ol>
<li>{read}</li>
<li>Ask the plan, in writing, which version of which policy applies to your date of service or your request.</li>
<li>If you are denied, the letter must say why and how to appeal. Use the deadline in that letter.</li>
<li>With Medicaid or CHIP, your state's rules count too. Ask your plan or state agency, and look in the denial notice for how to ask for a review or a state hearing.</li>
</ol>
<p>The <a href="{thp}">Trans Health Project</a> has guides to appeals.</p></section>"""

_NOT_APPLICABLE = re.compile(
    r"not applicable (?:for|to)|\bdo(?:es)? not apply\b|not a covered benefit|\| None\b", re.I
)


def says_not_applicable(change: dict) -> bool:
    """Whether newly added words say the policy, or part of it, does not apply to someone."""
    added = [text for edit in change["edits"] for mark, text in edit["parts"] if mark == "+"]
    return any(_NOT_APPLICABLE.search(text) for text in added + [n for n in whole_notes(change) if n.startswith("Added")])


def _lanes(spots: list[float], gap: float = 3.3) -> list[int]:
    """A row for each dot, so that dots close in time sit above each other, not on top."""
    ends: list[float] = []
    out = []
    for spot in spots:
        lane = next((i for i, end in enumerate(ends) if spot - end >= gap), len(ends))
        ends[lane:lane + 1] = [spot]
        out.append(lane)
    return out


def timeline(policies, changes, root: str, now: dt.datetime, caption: str) -> str:
    """Every change as a dot on a shared time axis, one row per insurer.

    Fill carries the meaning, not hue: a solid dot changed coverage wording, a
    hollow dot changed only other parts. The dots are too close together to be
    separate targets, so each whole row is one link that filters the list below.
    For a single policy the list is right under the chart and nothing is a link.
    """
    if not changes:
        return ""
    start = dt.date(min(_date_of(c).year for c in changes), 1, 1)
    end = dt.date(max(now.year, max(_date_of(c).year for c in changes)), 12, 31)
    span = (end - start).days

    def spot(date: dt.date) -> float:
        return 100 * (date - start).days / span

    def at(date: dt.date) -> str:
        return f"{spot(date):.2f}%"

    years = range(start.year, end.year + 1)
    ticks = "".join(f'<span class="tl-tick" style="left:{at(dt.date(y, 1, 1))}"></span>' for y in years)
    labels = "".join(
        f'<span style="left:{at(dt.date(y, 1, 1))};width:{100 / len(years):.2f}%">{y}</span>' for y in years
    )
    single = len(policies) == 1
    rows = []
    groups: dict[str, list] = {}
    for policy in policies:
        groups.setdefault(_company(policy["insurer"]), []).append(policy["id"])
    for company, ids in sorted(groups.items(), key=lambda g: g[0].lower()):
        mine = sorted((c for c in changes if c["id"] in ids), key=_date_of)
        lanes = _lanes([spot(_date_of(c)) for c in mine])
        dots = "".join(
            f'<span class="dot{" wording" if c["kind"] == "criteria" else ""}" style="left:{at(_date_of(c))};--lane:{lane}" '
            f'title="{escape(dated(c))}: {escape(counts_line(c))}"></span>'
            for c, lane in zip(mine, lanes)
        )
        wording = sum(c["kind"] == "criteria" for c in mine)
        spoken = f"{len(mine)} {'change' if len(mine) == 1 else 'changes'}, {wording} to coverage wording"
        track = f'<span class="tl-track" aria-hidden="true">{ticks}{dots}</span>'
        row = (
            f'<span class="vh">{spoken}</span>{track}'
            if single
            else f'<a href="#insurer={quote(company)}"><span class="tl-name">{escape(company)}<span class="vh">: {spoken}</span></span>{track}</a>'
        )
        rows.append(f'<li style="--lanes:{max(lanes, default=0) + 1}">{row}</li>')
    return (
        f'<figure class="timeline{" single" if single else ""}"><figcaption>{escape(caption)}</figcaption>'
        f'<div class="tl-head" aria-hidden="true"><span></span><div class="tl-years">{labels}</div></div>'
        f'<ul class="tl-rows">{"".join(rows)}</ul>'
        '<p class="tl-legend"><span><i class="dot wording"></i> changed coverage wording</span>'
        '<span><i class="dot"></i> changed other parts only</span></p></figure>'
    )


def bars(change: dict) -> str:
    """Where the edits fell, as one bar per part of the document."""
    top = max(change["counts"].values()) or 1
    rows = "".join(
        f'<div class="bar-row"><span class="bar-label">{KIND_LABEL[kind].capitalize()}</span>'
        f'<span class="bar-slot"><span class="bar{" quoted" if kind == "criteria" else ""}" '
        f'style="width:{max(100 * n / top, 1.5 if n else 0):.1f}%"></span></span>'
        f'<span class="bar-n">{n}</span></div>'
        for kind, n in change["counts"].items()
    )
    return f'<div class="bars" role="img" aria-label="{escape(counts_line(change))}">{rows}</div>'


HOW = """<ol class="steps">
<li><svg viewBox="0 0 48 48" aria-hidden="true"><rect x="10" y="5" width="28" height="38" rx="2"/><path d="M16 15h16M16 22h16M16 29h10"/></svg>
<strong>Read</strong> Each policy is downloaded from the insurer once a day.</li>
<li><svg viewBox="0 0 48 48" aria-hidden="true"><rect x="4" y="9" width="18" height="30" rx="2"/><rect x="26" y="9" width="18" height="30" rx="2"/><path d="M9 17h8M9 24h8M31 17h8M31 24h8M31 31h5"/></svg>
<strong>Compare</strong> The new copy is lined up against the last one, word by word.</li>
<li><svg viewBox="0 0 48 48" aria-hidden="true"><path d="M8 6v36" class="heavy"/><path d="M15 14h26M15 24h12M15 34h20"/><path d="M30 24h11" class="struck"/></svg>
<strong>List</strong> Words that were added or removed are shown, with links to both copies.</li>
</ol>"""


def contact_address(config: dict) -> str:
    """Where readers can write: the set address, or the code repository's issues page."""
    repo = config.get("repo_url")
    return config.get("contact_url") or (f"{repo}/issues" if repo else "")


def contact_link(config: dict, words: str) -> str:
    """A link with these words. An email address is also spelled out, for people with no mail program set up."""
    address = contact_address(config)
    email = address.removeprefix("mailto:") if address.startswith("mailto:") else ""
    return f'<a href="{escape(address)}">{words}</a>' + (f" ({escape(email)})" if email else "")


def shell(title: str, body: str, root: str, config: dict, description: str, path: str, feed: str = "feed.xml") -> str:
    name = escape(config.get("site_name", "Coverage Policy Watch"))
    canonical = f'<link rel="canonical" href="{escape(config["site_url"])}/{path}">' if config.get("site_url") else ""
    contact = f' <a href="{escape(contact_address(config))}">Contact</a>' if contact_address(config) else ""
    full_title = f"{escape(title)} | {name}" if title else f"{name}: gender-affirming care coverage policies"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{full_title}</title>
<meta name="description" content="{escape(description)}">
<meta property="og:title" content="{full_title}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:type" content="website">
<meta name="color-scheme" content="light dark">
{canonical}
<link rel="icon" href="{root}favicon.svg" type="image/svg+xml">
<link rel="alternate" type="application/atom+xml" title="Changes" href="{root}{feed}">
<link rel="stylesheet" href="{root}style.css">
</head>
<body>
<a class="skip" href="#main">Skip to main content</a>
<header class="site">
<a class="brand" href="{root}">{name}</a>
<nav aria-label="Main"><a href="{root}changes/">Changes</a><a href="{root}policies/">Policies</a><a href="{root}about/">About</a></nav>
</header>
<main id="main">
{body}
</main>
<footer class="site">
<p>This site is independent. It is not run by, or connected to, any insurer. It is not medical or legal advice.</p>
<p>An insurer's medical policy is not your plan. Your plan document decides what is covered; a policy says how the insurer judges medical need.</p>
<p>Quoted policy text belongs to the insurer and is shown in short excerpts to report what changed.</p>
<p><a href="{root}about/">How this works</a> <a href="{root}about/#who">Who runs this</a> <a href="{root}feed.xml">Feed</a> <a href="{root}data/">Data</a>{contact}</p>
</footer>
</body>
</html>
"""


# ---------- pages ----------

KEY = "<del>Struck words</del> were removed. <ins>Underlined words</ins> were added. Plain words are in both copies."
UNCHECKED = "Changes are found by software and may contain mistakes."
HOME_SHOWN = 6


def page_home(policies, changes, reviews, config, now) -> str:
    companies = sorted({_company(p["insurer"]) for p in policies}, key=str.lower)
    stale = [p for p in policies if is_stale(p, now)]
    parts = [
        '<section class="lead">',
        "<h1>See the exact words an insurer changed in its gender-affirming care policy</h1>",
        f'<p class="deck">This site reads {len(policies)} public medical policies from {len(companies)} insurers every day '
        "and lists what was added and removed.</p>",
        find_box(
            "Find your insurer",
            "Type part of its name, or a state for a regional plan.",
            "insurers",
            "",
        ),
        f'<details class="all" id="all-insurers"><summary>Show all {len(companies)} insurers</summary><ul class="insurers" id="insurers">',
    ]
    for company in companies:
        own = [p for p in policies if _company(p["insurer"]) == company]
        names = {p["insurer"] for p in own}
        heading = next(iter(names)) if len(names) == 1 else company  # keep "(Illinois, Texas ...)": people look for it
        links = []
        for policy in sorted(own, key=lambda p: (_topic(p) != "surgery", p["title"])):
            n = sum(c["id"] == policy["id"] for c in changes)
            plan = re.search(r"\(([^)]*)\)$", policy["insurer"]) if heading == company else None
            links.append(
                f'<span><a href="policies/{policy["id"]}/">{escape(policy["title"] + (f", {plan[1]}" if plan else ""))}</a> '
                f'<span class="n">{n or "no"} {"change" if n == 1 else "changes"} recorded</span></span>'
            )
        words = _find_words(company, [*names, *(f"{p['title']} {plan_type(p)}" for p in own)])
        parts.append(f'<li id="{_slug(company)}" data-find="{words}"><strong>{escape(heading)}</strong>{"".join(links)}</li>')
    parts.append(
        "</ul><p>Not listed? The insurer may publish no policy on the open web, or it has not been added yet. "
        f'The <a href="{THP}">Trans Health Project</a> keeps a wider list of insurer policies.</p></details></section>'
    )
    if stale:
        parts.append(
            f'<p class="notice" role="status">{len(stale)} of {len(policies)} policies could not be read from the '
            f"insurer in the last {STALE_DAYS} days, so changes to them may be missing. "
            '<a href="policies/">See which</a>.</p>'
        )
    # Lead with edits to coverage wording; code and date churn is on the full list.
    wording = [c for c in changes if c["kind"] == "criteria"]
    parts.append('<section aria-labelledby="latest-h"><h2 id="latest-h">Latest changes to coverage wording</h2>')
    if wording:
        parts.append(f'<p class="key">{KEY} {UNCHECKED}</p>')
    parts.append('<div class="feed">' + "".join(change_item(c, reviews, "") for c in wording[:HOME_SHOWN]))
    if not wording:
        parts.append("<p>No changes to coverage wording have been recorded yet.</p>")
    parts.append(f'</div><p><a href="changes/">See all {len(changes)} changes, with a timeline</a></p></section>')
    return shell(
        "",
        "\n".join(parts),
        "",
        config,
        "Tracks wording changes in insurers' gender-affirming care medical policies, with the exact words "
        "added and removed and links to both copies.",
        "",
    )


def page_changes(policies, changes, reviews, config, now) -> str:
    groups: dict[str, set] = {}
    for change in changes:
        groups.setdefault(_company(change["insurer"]), set()).add(change["insurer"])
    insurers = sorted((next(iter(n)) if len(n) == 1 else company, company) for company, n in groups.items())
    years = sorted({when(c)[0] for c in changes}, reverse=True)
    options = "".join(f'<option value="{escape(v)}">{escape(label)}</option>' for label, v in insurers)
    year_options = "".join(f"<option>{y}</option>" for y in years)
    seen = {slug: label for c in changes for slug, label in mention_labels(c)}
    fixed = [(s, MENTION_LABELS[s][0]) for s in MENTION_LABELS if s in seen]
    care = [(re.sub(r"[^a-z]+", "-", name), name) for name, _, _ in _CARE if re.sub(r"[^a-z]+", "-", name) in seen]
    mention_options = "".join(f'<option value="{s}">{escape(label)}</option>' for s, label in fixed + care)
    chart = timeline(
        [p for p in policies if any(c["id"] == p["id"] for c in changes)], changes, "../", now,
        "One dot is one change. Select an insurer to list only its changes. Insurers with no recorded change are left out.",
    )
    body = f"""<h1>Changes</h1>
<p class="deck">{len(changes)} changes, newest first, by the date the insurer printed on the new version where there is one. A span means the two copies are far apart. {UNCHECKED}</p>
<details class="chart" id="chart" open><summary>Timeline by insurer</summary>
<a class="skip" href="#list">Skip the timeline</a>
{chart}
</details>
<h2 id="list" tabindex="-1">List of changes</h2>
<form class="filters" id="filters" hidden>
<label>Insurer <select name="insurer"><option value="">All insurers</option>{options}</select></label>
<label>About <select name="topic"><option value="">Surgery and hormones</option><option value="surgery">Surgery and procedures</option><option value="hormones">Hormones and puberty suppression</option></select></label>
<label>Year <select name="year"><option value="">All years</option>{year_options}</select></label>
<label>Mentions <select name="mentions" aria-describedby="m-hint"><option value="">Anything</option>{mention_options}</select></label>
<label>Show <select name="show"><option value="">Everything</option><option value="criteria">Coverage wording only</option>{'<option value="checked">Double-checked only</option>' if reviews else ""}</select></label>
<label>Search names and quoted text <input type="search" name="q" autocomplete="off" aria-describedby="q-hint"></label>
<button type="reset">Clear filters</button>
<p id="m-hint" class="hint">"Mentions" looks only at the words that were added or removed. It can miss things, and a mention does not say what the change does.</p>
<p id="q-hint" class="hint">Everyday words work too: "top surgery" also finds mastectomy, and "puberty blockers" finds the drug names. A match means the words appear in a change, not that the care is covered. Your search words are not sent anywhere or added to the page address.</p>
</form>
<p id="shown" class="shown" role="status" aria-live="polite"></p>
<p class="key">{KEY}</p>
<div class="feed" id="feed">
{"".join(change_item(c, reviews, "../", "h3") for c in changes)}
</div>
<button type="button" id="more" class="show-more" hidden>Show more</button>
<p id="none" hidden>Nothing here matches. That does not mean nothing changed: this site quotes only part of each change, never
quotes billing codes, and does not cover every insurer. Try another word, or clear the filters to see all {len(changes)}.</p>
<script src="../filter.js" defer></script>"""
    return shell("Changes", body, "../", config, "Every recorded wording change, newest first.", "changes/")


def _printed(value: str | None) -> str:
    return escape(value) if value else '<span class="absent">not found</span>'


def page_change(change, policy, reviews, config) -> str:
    review = reviews.get(change["key"])
    root = "../../"
    before, after = change["meta_before"] or {}, change["meta_after"] or {}
    rows = "".join(
        f'<tr><th scope="row">{label}</th><td>{_printed(before.get(key))}</td><td>{_printed(after.get(key))}</td></tr>'
        for key, label in (("effective", "Effective"), ("last_review", "Last review"), ("next_review", "Next review"))
    )
    latest = "the insurer's site" if change["origin"] == "live" else "an Internet Archive copy"
    quoted = len(change["edits"])
    parts = [
        f'<p class="crumb"><a href="{root}changes/">Changes</a> / '
        f'<a href="{root}policies/{change["id"]}/">{escape(change["insurer"])}</a></p>',
        f'<h1>{escape(change["insurer"])} <span class="policy-name">{escape(change["title"])}</span></h1>',
        f'<p class="deck">{escape(dated(change))}</p>',
    ]
    if long_gap(change):
        version = change.get("version_date")
        newest = f" The newer copy is marked {'effective' if version[0] == 'effective' else 'last reviewed'} {escape(version[1])}." if version else ""
        parts.append(
            f'<p class="notice">No copy saved between {_day(change["previous_ts"])} and {_day(change["seen_ts"])} could be '
            f"compared. These edits may have been made at different times, in more than one version.{newest}</p>"
        )
    if review:
        parts.append(
            f'<section class="reviewed"><h2>In short</h2><p class="summary">{escape(review["summary"])}</p>'
            f'<p class="status checked">{review_label(review)} Checked {_day(review["checked"].replace("-", ""))}. '
            f'<a href="{root}about/#checked">What this means</a></p></section>'
        )
    else:
        parts.append(
            '<p class="status">Found by software, not checked further. Read both copies before you rely on it; '
            "a table that was only rearranged can show up as edits.</p>"
        )
    if mention_labels(change):
        parts.append(f'<p class="tally">{escape(mentions_line(change).strip())} This is a word match. It can miss things '
                     "and does not say what the change does.</p>")
    notes = whole_notes(change)
    if notes:
        parts.append("<h2>What the insurer says it changed</h2>")
        parts.append('<p class="key">From the revision history in the document. It may leave things out.</p>')
        parts += [f'<p class="redline note">{escape(note)}</p>' for note in notes]
    if says_not_applicable(change):
        parts.append(
            '<p class="notice">Words like "does not apply" or "not applicable" mean this policy is not the one used there. '
            "They do not say whether the care is covered another way. Ask the plan which rules it uses instead.</p>"
        )
    parts.append("<h2>Edits to coverage wording</h2>")
    if quoted:
        bar = " A bar (|) marks the next column of a table." if any("|" in t for e in change["edits"] for _, t in e["parts"]) else ""
        parts.append(f'<p class="key">{KEY}{bar}</p>')
        parts += [redline(edit) for edit in change["edits"]]
        hidden = change["counts"]["criteria"] - sum(edit["edits"] for edit in change["edits"])
        if hidden > 0:
            parts.append(f"<p>{hidden} more edits are not shown here. Compare the two copies below to see them.</p>")
    else:
        parts.append(
            "<p>The quoted text for this change is not shown. Compare the two copies below.</p>"
            if change["counts"]["criteria"]
            else "<p>None. This version changed other parts of the document, which this site counts but does not quote.</p>"
        )
    parts.append(NEXT.format(read='<a href="#copies">Open both copies</a> and read the section yourself.', thp=THP))
    after_link = (
        f'<li><a href="{archive_link(change["url"], change["seen_ts"])}">Copy from after</a>, '
        f"saved {_day(change['seen_ts'])} by the Internet Archive</li>"
        if change["origin"] == "archive"
        else f'<li><a href="{escape(change["url"])}">Copy from after</a>, read from the insurer on '
        f"{_day(change['seen_ts'])}. The insurer's address always shows its newest version.</li>"
    )
    parts.append(
        '<h2 id="copies">Compare the copies yourself</h2><ul>'
        f'<li><a href="{archive_link(change["url"], change["previous_ts"])}">Copy from before</a>: '
        f"the Internet Archive's copy nearest {_day(change['previous_ts'])}</li>{after_link}</ul>"
    )
    parts.append(cite_box(change_citation(change), change["url"] if change["origin"] == "live" else None, root))
    parts.append("<h2>Where the edits fell</h2>" + bars(change))
    parts.append(
        '<h2>Dates printed on each copy</h2><div class="scroll"><table><thead><tr><td></td><th scope="col">Before</th>'
        f'<th scope="col">After</th></tr></thead><tbody>{rows}</tbody></table></div>'
        f'<p>This change was first seen in {latest}. <a href="{root}about/#dates">How changes are dated</a>.</p>'
    )
    if policy:
        parts.append(f'<p><a href="{root}policies/{change["id"]}/">All changes to this policy</a></p>')
    description = review["summary"] if review else f"{change['insurer']}: {dated(change)}. {counts_line(change)}."
    return shell(
        f"{change['insurer']}: {dated(change)}", "\n".join(parts), root, config, description, f"changes/{change['key']}/"
    )


def _printed_phrase(meta: dict | None) -> str:
    """The dates an insurer printed on a version, as words: "effective 01/01/2026, last reviewed 05/02/2026"."""
    meta = meta or {}
    found = [f"{label} {meta[key]}" for key, label in (("effective", "effective"), ("last_review", "last reviewed")) if meta.get(key)]
    return ", ".join(found)


def cite_box(lines: list[str], save_url: str | None, root: str) -> str:
    """F6: a citation of the insurer's copies, ready to paste. It cites the copies, not this site's comparison."""
    text = "\n".join(lines)
    save = (
        f'<p class="hint">The insurer\'s address shows only its newest version. To keep a copy of this exact version, '
        f'<a href="https://web.archive.org/save/{escape(save_url)}">ask the Internet Archive to save it now</a>.</p>'
        if save_url else ""
    )
    return (
        '<section class="cite" aria-labelledby="cite-h"><h2 id="cite-h">Cite the copies</h2>'
        "<p>This cites the insurer's documents and the saved copies, not this site's comparison.</p>"
        f'<pre id="cite-text" class="cite-text">{escape(text)}</pre>'
        '<p><button type="button" class="copy" data-copy="cite-text" hidden>Copy citation</button> '
        f'<span class="copied" role="status" aria-live="polite"></span></p>{save}'
        f'<script src="{root}cite.js" defer></script></section>'
    )


def change_citation(change: dict) -> list[str]:
    printed = _printed_phrase(change["meta_after"])
    lines = [f'{change["insurer"]}. "{change["title"]}."' + (f" Version {printed}." if printed else "")]
    if change["origin"] == "live":
        lines.append(f"Read from the insurer's site on {_day(change['seen_ts'])}: {change['url']}")
    else:
        lines.append(f"Internet Archive copy saved {_day(change['seen_ts'])}: {archive_link(change['url'], change['seen_ts'])}")
    before = _printed_phrase(change["meta_before"])
    lines.append(
        f"Earlier version{f' ({before})' if before else ''}: Internet Archive copy nearest {_day(change['previous_ts'])}: "
        f"{archive_link(change['url'], change['previous_ts'])}"
    )
    return lines


def version_rows(policy: dict, mine: list[dict]) -> list[dict]:
    """F3: what the saved copies show for each stretch of time, oldest first, with the gaps between versions.

    A version is known from the first copy that shows it to the last one that does. Between the last copy of
    one version and the first copy of the next, which wording was up is not known.
    """
    ordered = sorted(mine, key=lambda c: c["seen_ts"])
    start = policy.get("first_ts")
    meta = ordered[0]["meta_before"] if ordered else policy.get("meta")
    rows = []
    for change in ordered:
        if start and change["previous_ts"] >= start:
            rows.append({"kind": "version", "from": start, "to": change["previous_ts"], "meta": meta})
        rows.append({"kind": "gap", "from": change["previous_ts"], "to": change["seen_ts"], "change": change})
        start, meta = change["seen_ts"], change["meta_after"]
    end = policy.get("last_ok_ts") or policy.get("latest_ts")
    if start and end and end >= start:
        rows.append({"kind": "version", "from": start, "to": end, "meta": meta})
    return rows


def versions_section(policy: dict, mine: list[dict], root: str) -> str:
    rows = version_rows(policy, mine)
    if not rows:
        return ""
    cells = []
    for row in rows:
        span = _day(row["from"]) if row["from"][:8] == row["to"][:8] else f"{_day(row['from'])} to {_day(row['to'])}"
        if row["kind"] == "version":
            printed = _printed_phrase(row["meta"])
            what = f"One version{f', printed {escape(printed)}' if printed else ', no printed dates found'}. " \
                   f'<a href="{archive_link(policy["url"], row["from"])}">Internet Archive copy nearest {_day(row["from"])}</a>'
        else:
            what = (f'Changed somewhere in this stretch. Which wording was up is not known. '
                    f'<a href="{root}changes/{row["change"]["key"]}/">See the change</a>')
        cells.append(
            f'<tr data-kind="{row["kind"]}" data-from="{row["from"][:8]}" data-to="{row["to"][:8]}">'
            f'<th scope="row">{span}</th><td>{what}</td></tr>'
        )
    first, last = rows[0]["from"][:8], rows[-1]["to"][:8]
    return f"""<section class="versions" aria-labelledby="versions-h"><h2 id="versions-h">Which version on a date?</h2>
<form class="when" id="when" hidden><label for="when-date">Date to look up</label>
<input type="date" id="when-date" min="{first[:4]}-{first[4:6]}-{first[6:]}">
<p class="answer" id="when-out" role="status" aria-live="polite"></p></form>
<div class="scroll"><table id="versions"><thead><tr><th scope="col">Dates</th><th scope="col">What the saved copies show</th></tr></thead>
<tbody>{"".join(cells)}</tbody></table></div>
<p class="hint">This is the version that was on the insurer's site, not the date it took effect for a claim; look at the
printed effective date for that. Copies are spot checks: between two copies with the same wording, a short-lived version
could be missed. Before {_day(first)} and after {_day(last)}, this site does not know.</p>
<script src="{root}when.js" defer></script></section>"""


def _read_status(policy: dict, now: dt.datetime) -> str:
    if not policy.get("last_ok_ts"):
        return '<span class="warn">Never read from the insurer</span>'
    if is_stale(policy, now):
        detail = (policy.get("check") or {}).get("detail") or "no reason recorded"
        return f'<span class="warn">Not read since {_day(policy["last_ok_ts"])}: {escape(detail)}</span>'
    return _day(policy["last_ok_ts"])


def page_policies(policies, changes, config, now) -> str:
    tables = []
    for topic, label in TOPIC_LABEL.items():
        rows = []
        for policy in sorted((p for p in policies if _topic(p) == topic), key=lambda p: (p["insurer"], p["title"])):
            meta = policy.get("meta") or {}
            n = sum(c["id"] == policy["id"] for c in changes)
            words = _find_words(_company(policy["insurer"]), [policy["insurer"], policy["title"], plan_type(policy)])
            rows.append(
                f'<tr data-find="{words}"><th scope="row"><a href="{policy["id"]}/">{escape(policy["insurer"])}</a>'
                f'<span class="policy-name">{escape(policy["title"])}</span></th>'
                f"<td data-label=\"Effective\">{_printed(meta.get('effective'))}</td>"
                f"<td data-label=\"Last review\">{_printed(meta.get('last_review'))}</td>"
                f'<td data-label="Changes">{n}</td><td data-label="Last read">{_read_status(policy, now)}</td></tr>'
            )
        if rows:
            tables.append(
                f'<section class="group"><h2 id="{topic}">{label} ({len(rows)})</h2><table class="policies">'
                '<thead><tr><th scope="col">Insurer and policy</th><th scope="col">Effective</th>'
                '<th scope="col">Last review</th><th scope="col">Changes</th><th scope="col">Last read</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table></section>'
            )
    body = f"""<h1>Policies</h1>
<p class="deck">{len(policies)} policies are read from the insurers once a day. Dates are shown as the insurer prints them. "Not found" means the software did not find one, not that the insurer gives none.</p>
{find_box("Find a policy", "Type part of an insurer, a drug or a plan type, such as Medicaid.", "policy-tables", "../")}
<div id="policy-tables">
{"".join(tables)}
</div>
<h2>Insurers that are not here</h2>
<p>Some insurers publish no gender-affirming care policy on the open web, and some forbid automated reading of their
site; this site respects that. Some give every version a new address, so a change could not be seen. To suggest one, see
<a href="../about/#add">how to add a policy</a>.</p>"""
    return shell("Policies", body, "../", config, "The insurer medical policies this site reads each day.", "policies/")


def page_policy(policy, changes, reviews, config, now) -> str:
    root = "../../"
    meta = policy.get("meta") or {}
    mine = [c for c in changes if c["id"] == policy["id"]]
    facts = "".join(
        f"<div><dt>{label}</dt><dd>{value}</dd></div>"
        for label, value in (
            ("Covers", TOPIC_LABEL[_topic(policy)]),
            ("Kind of plan", plan_type(policy) or '<span class="absent">not in its name</span>'),
            ("Effective", _printed(meta.get("effective"))),
            ("Last review", _printed(meta.get("last_review"))),
            ("Last read from the insurer", _read_status(policy, now)),
        )
    )
    parts = [
        f'<p class="crumb"><a href="{root}policies/">Policies</a></p>',
        f'<h1>{escape(policy["insurer"])} <span class="policy-name">{escape(policy["title"])}</span></h1>',
        f'<p class="deck"><a href="{escape(policy["url"])}">Read the current policy on the insurer\'s site</a></p>',
    ]
    if policy.get("note"):
        parts.append(f'<p class="notice">{escape(policy["note"])}</p>')
    if policy.get("scope") == "mixed":
        parts.append(
            "<p>This document covers other conditions too. Only edits that sit near its gender dysphoria wording "
            "are quoted; the rest are counted as other conditions.</p>"
        )
    parts.append(f'<dl class="facts">{facts}</dl>')
    parts.append(f"<h2>Changes recorded ({len(mine)})</h2>")
    if policy.get("first_ts"):
        printed = policy.get("first_meta") or {}
        label, date = next(
            ((l, printed[k]) for k, l in (("effective", "effective"), ("last_review", "last reviewed")) if printed.get(k)),
            ("", ""),
        )
        marked = f", marked {label} {escape(date)}" if date else ""
        parts.append(
            f'<p>The oldest copy this site has is from {_day(policy["first_ts"])}{marked}. '
            "Changes made before then are not known here.</p>"
        )
    if mine:
        parts.append(timeline([policy], mine, root, now, "When this policy changed. Each change is listed below."))
        parts.append(f'<p class="key">{KEY} {UNCHECKED}</p>')
        parts.append('<div class="feed">' + "".join(change_item(c, reviews, root, "h3", False) for c in mine) + "</div>")
    else:
        parts.append(
            "<p>No change has been recorded for this policy. Either the wording has not changed since this site "
            "started reading it, or no earlier copy exists to compare with.</p>"
        )
    parts.append(versions_section(policy, mine, root))
    parts.append(
        NEXT.format(read=f'<a href="{escape(policy["url"])}">Open the current policy</a> and read it yourself.', thp=THP)
    )
    if policy.get("last_ok_ts"):
        printed = _printed_phrase(policy.get("meta"))
        parts.append(cite_box(
            [f'{policy["insurer"]}. "{policy["title"]}."' + (f" Version {printed}." if printed else ""),
             f"Read from the insurer's site on {_day(policy['last_ok_ts'])}: {policy['url']}"],
            policy["url"], root))
    parts.append(
        "<h2>Follow this policy</h2><p>Paste this address into a feed reader to hear about new changes: "
        '<a href="feed.xml">feed for this policy</a>.</p>'
    )
    return shell(
        f"{policy['insurer']}: {policy['title']}",
        "\n".join(parts),
        root,
        config,
        f"Recorded wording changes to {policy['insurer']}'s policy {policy['title']}.",
        f"policies/{policy['id']}/",
        f"policies/{policy['id']}/feed.xml",
    )


def page_about(policies, config, checked: bool = False) -> str:
    repo = config.get("repo_url")
    contact = contact_address(config)
    report = (
        f"{contact_link(config, 'Report it here')}."
        if contact
        else "A way to report problems will be listed here when the site opens to the public."
    )
    source = f'The code is open source: <a href="{escape(repo)}">{escape(repo)}</a>.' if repo else "The code is open source."
    runner = escape(config.get("run_by") or config.get("site_name", "Coverage Policy Watch"))
    reach = (
        f"To ask a question or report a mistake: {contact_link(config, 'contact the project')}."
        if contact
        else "A contact address will be listed here before the site opens to the public."
    )
    who = (
        f"<p>This site is run as an independent project called {runner}. It does not name the person behind it. "
        f"It is not run by, or connected to, any insurer.</p>\n<p>{reach}</p>"
    )
    body = f"""<h1>About</h1>
<p class="deck">What this site does, how far to trust it, and what to do if a change affects you.</p>

<h2 id="what">What this is</h2>
<p>Insurers publish medical policies that say when they consider gender-affirming care medically necessary. They
revise them from time to time, and a member may never hear about it. This site reads {len(policies)} of those policies once a day, keeps a private copy,
and lists every wording change with the words that were added and removed.</p>
<p>It reports what the text says. It does not say whether a change is good or bad, and it does not interpret what a
change means for any one person.</p>

<h2 id="who">Who runs this</h2>
{who}

<h2 id="plan">A policy is not your plan</h2>
<p>Your plan document decides what is covered. The medical policy says how the insurer judges medical need for
services the plan covers. Employer plans that pay their own claims can follow the policy, change it, or exclude the
care entirely. State law can also override a policy. Always check your own plan document.</p>

<h2 id="affected">If a change affects you</h2>
<ol>
<li>Open both copies linked from the change and read the section yourself.</li>
<li>Ask your insurer in writing which policy version applies to your date of service or your prior authorization.</li>
<li>If you are denied, the denial letter must say why and how to appeal. Appeal deadlines are short, so note the date.</li>
<li>With Medicaid or CHIP, your state's rules count too. Ask your plan or state agency, and look in the denial notice for how to ask for a review or a state hearing.</li>
<li>The <a href="{THP}">Trans Health Project</a> has guides to appeals and a wider list of insurer policies.</li>
</ol>

<h2 id="how">How a change is found</h2>
{HOW}
<p>Each day the software downloads each policy from the insurer's public address and turns it into plain text.
It lines the new text up against the last copy, sentence by sentence and then word by word. Text that only moved,
re-wrapped or changed its hyphenation is ignored. Tables are read row by row, so a rule for one state is not mixed with the
next. What is left is sorted by the part of the document it sits in:
coverage wording, background text, billing codes, references, or dates and boilerplate. Only edits to coverage wording
are quoted.</p>
<p>History from before the site started comes from copies saved by the Internet Archive.</p>

<h2 id="checked">How far a change has been checked</h2>
<p><strong>Found by software.</strong> {"Most changes" if checked else "Every change so far"}. The comparison found them and nothing further was done. Treat one
as a pointer to where to look.</p>
<p><strong>Double-checked.</strong> Both copies were downloaded again, their text was extracted a second way, and the
key phrase behind the summary was confirmed to be in one copy and missing from the other. Any other edits listed for
that change were not checked this way. The short summary was written with AI and has
not yet been read by a person.</p>
<p><strong>Read by a person.</strong> A person opened both copies, read the section, and agreed with the summary. A
change carries this label only after that has happened.</p>

<h2 id="dates">How changes are dated</h2>
<p>A change is dated by what the insurer prints on the new version: its effective date, or its review date when the
effective date did not move. For some policies no printed date is found, and some insurers change the text without changing the date. Those
changes are dated by the two copies they fall between.</p>
<p>When the two copies are more than 180 days apart, the site shows the span instead of one date. Versions in between may
be missing, so the edits may have been made at different times.</p>

<h2 id="mentions">What a change is filed under</h2>
<p>The "About" filter files each change under its policy's subject, and also under hormones or surgery when the quoted
words that changed name one. That is a word match. It does not mean the rules for that care changed, and a change the
quotes do not cover can be missed.</p>
<p>The "Mentions" labels work the same way. A change is labeled with age or minors, letters or assessments, a state,
or a kind of care, such as top surgery or puberty blockers, when the words that were added or removed name it. The
words that stayed the same are not counted. A label says the words are there. It does not say whether the change
widened or narrowed anything.</p>
<p>Search also takes everyday words. "Top surgery" finds changes that say mastectomy or chest reconstruction, and
"puberty blockers" finds the drug names. A match is not a sign that the care is covered.</p>
<p>The kind of plan is shown only when the policy's or insurer's name gives it.</p>
<h2 id="version-on-a-date">Which version was up on a date</h2>
<p>Each policy page lists the stretches of time its saved copies cover. Between the last copy of one version and the
first copy of the next, which wording was on the insurer's site is not known, and the page says so. The version on the
site is not always the one that applied to a claim; the printed effective date says when an insurer meant it to apply.</p>

<h2 id="limits">What this site gets wrong</h2>
<ul>
<li>A table that was rearranged can still show up as edits to coverage wording.</li>
<li>Search looks through names and quoted text only. Billing codes, and edits beyond the 40 excerpts kept for each change, are not searched.</li>
<li>When a whole section is rewritten, a removed phrase can be shown beside an added phrase it did not become.
Two numbers side by side do not always mean one replaced the other.</li>
<li>If an insurer reverts to the exact text of an older version, that is not reported.</li>
<li>The "Mentions" labels and everyday search words are a fixed word list. A term the list does not know, or a
misspelling in the policy, is missed.</li>
<li>Sections are recognized by their headings. An unusual heading can put background text under coverage wording.</li>
<li>It covers the policies listed on the <a href="../policies/">policies page</a> and no others. Many insurers publish
no separate hormone policy, so hormone coverage is thinner than surgery coverage.</li>
<li>Some hormone policies cover other conditions too. In those, only edits near the gender dysphoria wording are quoted.</li>
<li>If an insurer's site cannot be read, the policies page says so and since when.</li>
</ul>
<p>Found a mistake? {report}</p>

<h2 id="follow">Follow changes</h2>
<p>There is no email list and no account. Paste the <a href="../feed.xml">feed address</a> into a feed reader to hear
about every change, or use the feed on any single policy's page.</p>

<h2 id="privacy">Privacy</h2>
<p>This site sets no cookies, runs no analytics and loads nothing from other companies. Filters and search boxes
run in your browser. What you type in a search box is not sent, stored or put in the page address. The other filters on the
changes page are in the address, so that you can share a filtered list. The company that hosts the site can see the same technical request details any web host sees.</p>

<h2 id="data">Data and reuse</h2>
<p>The change list is available as <a href="../data/changes.json">JSON</a> and <a href="../data/changes.csv">CSV</a>,
and the policy list as <a href="../data/policies.json">JSON</a>. {source} Full policy text is not republished here;
it belongs to each insurer and stays at the insurer's address.</p>

<h2 id="add">Add a policy</h2>
<p>A policy can be added when the insurer publishes it at a stable public address and its robots rules allow reading
it. {report if contact else "Suggestions open when the site does."}</p>"""
    return shell(
        "About", body, "../", config,
        "How Coverage Policy Watch works, its limits, and what to do if a change affects you.", "about/",
    )


DICTIONARY = (
    ("key", "Permanent name of the change. Use it to refer to one."),
    ("insurer, policy", "Names as shown on this site."),
    ("plan_type", "Medicaid, Medicare Advantage or Commercial, only when the name of the insurer or policy says so. Empty means not stated."),
    ("subject", "The policy's own subject: surgery or hormones."),
    ("mentions", "Care named in the quoted words that changed: surgery, hormones, both or neither. A word match, not a judgment."),
    ("labels", "What the added or removed words mention, separated by semicolons: age or minors, letters or assessments, states, and kinds of care such as top surgery. A word match that can miss things. It does not say what the change does."),
    ("dated_by, printed_date", "Which date the insurer printed on the new version, and that date as printed. Empty when none was found or it did not move."),
    ("copy_before, copy_after", "When the two compared copies were saved (YYYYMMDD)."),
    ("long_gap", "Yes when the copies are more than 180 days apart, so versions in between may be missing."),
    ("coverage_wording_edits", "How many separate edits fell in coverage wording. Not a measure of importance."),
    ("check", "How far the change was checked: software only, double-checked, or read by a person."),
    ("summary", "A short description, when one has been written."),
    ("page", "The change's page on this site."),
    ("policy_address", "The insurer's address for the policy. It shows the newest version only."),
)


def page_data(config) -> str:
    rows = "".join(f'<tr><th scope="row">{name}</th><td>{escape(text)}</td></tr>' for name, text in DICTIONARY)
    body = f"""<h1>Data</h1>
<p class="deck">Everything on this site, in files you can load into a spreadsheet or a program.</p>
<ul>
<li><a href="changes.csv">changes.csv</a>: one row per change, for spreadsheets</li>
<li><a href="changes.json">changes.json</a>: every change with its quoted edits</li>
<li><a href="policies.json">policies.json</a>: the policies read each day and their printed dates</li>
<li><a href="../feed.xml">feed.xml</a>: the newest changes as an Atom feed</li>
</ul>
<p>Entries are never edited after they are published. Summaries are kept in a separate file, so
you can tell them from what the comparison found.</p>

<h2 id="not">What not to conclude</h2>
<ul>
<li>The number of changes does not show which insurer is stricter or revises more. Some policies have years of saved copies and some have one.</li>
<li>No recorded change does not mean no change. Older versions may never have been saved.</li>
<li>An edit count says nothing about size. One edit can be a date or a whole rule.</li>
<li>A policy that does not apply somewhere does not mean the care is not covered there.</li>
<li>These policies are not a sample of all insurers. They are the ones that could be read at a fixed public address.</li>
</ul>

<h2 id="cite">How to cite</h2>
<p>For what a policy said, cite the insurer's document and the saved copy, not this site. Each change page links to both copies. For example:</p>
<p class="redline note">Insurer, "Policy title," effective date as printed, copy saved by the Internet Archive on (date), (archive address).</p>
<p>To cite the comparison itself, give the site name, the change's key, its page address and the date you read it.</p>

<h2 id="fields">Columns in changes.csv</h2>
<table class="fields"><thead><tr><th scope="col">Column</th><th scope="col">Meaning</th></tr></thead><tbody>{rows}</tbody></table>"""
    return shell("Data", body, "../", config, "Download the change list and policy list.", "data/")


def page_404(config) -> str:
    base = config.get("site_url", "")
    body = f"""<h1>That page is not here</h1>
<p class="deck">The address may be mistyped, or the page may have moved.</p>
<p><a href="{escape(base)}/">Go to the front page</a>, or see <a href="{escape(base)}/changes/">all changes</a>.</p>"""
    return shell("Page not found", body, f"{base}/", config, "Page not found.", "404.html")


# ---------- feeds and data ----------

def atom(changes, reviews, config, title: str, path: str) -> str:
    base = config.get("site_url", "")
    updated = _iso(max((c["seen_ts"] for c in changes), default="20260101000000"))
    entries = []
    for change in changes[:60]:
        review = reviews.get(change["key"])
        text = review["summary"] if review else f"{counts_line(change)}. {review_label(None)}."
        link = f'<link href="{escape(base)}/changes/{change["key"]}/"/>' if base else ""
        entries.append(
            f"<entry><id>urn:coverage-policy-watch:{change['key']}</id>"
            f"<title>{escape(change['insurer'])}: {escape(dated(change))}</title>"
            f"<updated>{_iso(change['seen_ts'])}</updated>{link}"
            f"<summary>{escape(change['title'])}. {escape(text)}</summary></entry>"
        )
    self_link = f'<link rel="self" href="{escape(base)}/{path}"/><link href="{escape(base)}/"/>' if base else ""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">'
        f"<id>urn:coverage-policy-watch:{escape(path)}</id><title>{escape(title)}</title>"
        f"<updated>{updated}</updated><author><name>{escape(config.get('site_name', 'Coverage Policy Watch'))}</name></author>"
        f"{self_link}{''.join(entries)}</feed>\n"
    )


def changes_csv(changes, reviews, config) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([name for names, _ in DICTIONARY for name in names.split(", ")])
    checks = {None: "software only", "person": "read by a person"}
    for c in changes:
        label, printed = c["version_date"] or ("", "")
        review = reviews.get(c["key"])
        writer.writerow(
            [c["key"], c["insurer"], c["title"], plan_type(c), _TOPIC_OF.get(c["id"], "surgery"), " and ".join(mentions(c)),
             "; ".join(lab for _, lab in mention_labels(c)), label, printed, c["previous_ts"][:8], c["seen_ts"][:8], "yes" if long_gap(c) else "no",
             c["counts"]["criteria"], checks.get(review and review.get("by"), "double-checked"),
             review["summary"] if review else "", _page_address(c, config), c["url"]]
        )
    return out.getvalue()


def _page_address(change: dict, config: dict) -> str:
    """The change's page: a full address once the site has one, until then the path within it."""
    return f"{config.get('site_url', '')}/changes/{change['key']}/".lstrip("/")


def write(out: Path, policies, changes, reviews, config, now: dt.datetime) -> int:
    """Write every page. Returns the number of HTML pages."""
    changes = sorted(changes, key=when, reverse=True)
    by_id = {p["id"]: p for p in policies}
    _TOPIC_OF.clear()
    _TOPIC_OF.update({p["id"]: _topic(p) for p in policies})
    pages = {
        "index.html": page_home(policies, changes, reviews, config, now),
        "changes/index.html": page_changes(policies, changes, reviews, config, now),
        "policies/index.html": page_policies(policies, changes, config, now),
        "about/index.html": page_about(policies, config, bool(reviews)),
        "data/index.html": page_data(config),
        "404.html": page_404(config),
    }
    for change in changes:
        pages[f"changes/{change['key']}/index.html"] = page_change(change, by_id.get(change["id"]), reviews, config)
    files = {
        "feed.xml": atom(changes, reviews, config, "Coverage Policy Watch: all changes", "feed.xml"),
        "search.json": json.dumps(search_index(changes, reviews), ensure_ascii=False),
        "data/changes.json": json.dumps(
            [{**c, "page": _page_address(c, config), "plan_type": plan_type(c), "mentions": mentions(c),
              "labels": [lab for _, lab in mention_labels(c)]} for c in changes], indent=1, ensure_ascii=False),
        "data/policies.json": json.dumps([{**p, "plan_type": plan_type(p)} for p in policies], indent=1, ensure_ascii=False),
        "data/changes.csv": changes_csv(changes, reviews, config),
        "robots.txt": "User-agent: *\nAllow: /\n"
        + (f"Sitemap: {config['site_url']}/sitemap.xml\n" if config.get("site_url") else ""),
    }
    for policy in policies:
        mine = [c for c in changes if c["id"] == policy["id"]]
        pages[f"policies/{policy['id']}/index.html"] = page_policy(policy, changes, reviews, config, now)
        files[f"policies/{policy['id']}/feed.xml"] = atom(
            mine, reviews, config, f"{policy['insurer']}: {policy['title']}", f"policies/{policy['id']}/feed.xml"
        )
    if config.get("site_url"):
        urls = [name.removesuffix("index.html") for name in pages if name != "404.html"]
        files["sitemap.xml"] = (
            '<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{escape(config['site_url'])}/{u}</loc></url>" for u in sorted(urls))
            + "</urlset>\n"
        )
    for asset in ASSETS.iterdir():
        files[asset.name] = asset.read_text()
    for name, text in {**pages, **files}.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    return len(pages)
