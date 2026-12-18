# Coverage Policy Watch

Coverage Policy Watch reads 67 public insurer medical policies on
gender-affirming care once a day. It compares each new copy with the last one,
word by word, and publishes a static website that lists every wording change.
Each change shows short quoted edits, the dates the insurer printed, and links
to the copy from before and the copy from after.

It is for people who need to know when an insurer changed its written rules:
patients and their families, clinic staff who file prior authorizations,
advocates, reporters, and researchers.

## What it does not do

- It is not medical or legal advice.
- A policy is not a plan. Your plan document decides what is covered. A medical
  policy says how the insurer judges medical need for services the plan covers.
- It reports wording. It does not interpret what a change means, and it does
  not say whether a change is good or bad.
- It does not republish the policies. Full policy text stays in a private
  folder and is never committed or published.

## Quick start

You need Python 3.12 or newer and the `pdftotext` program from poppler
(`brew install poppler` on macOS, `apt install poppler-utils` on Debian and
Ubuntu). There are no Python dependencies outside the standard library.

    python3 -m policywatch.cli update
    python3 -m http.server 8765 --directory site

Then open http://localhost:8765 in a browser.

The first `update` takes a few minutes. For each policy with no stored copies
it first loads older copies from the Internet Archive, then reads the live
policy from the insurer, then writes the ledger and the site.

Run the tests with:

    python3 -m unittest discover -s tests

The `Makefile` has shortcuts: `make test`, `make update`, `make render`,
`make serve`, `make health`.

## Commands

Run each as `python3 -m policywatch.cli <command>`.

| Command | What it does |
| --- | --- |
| `fetch` | Reads each policy from the insurer and stores a private copy in `data/state/`. `--only <id> ...` limits it to some policies. `--strict` exits 1 if any policy could not be read. |
| `backfill --since 2024` | Loads older copies from the Internet Archive, from the given year on. Takes `--only` too. Copies already stored are skipped. |
| `reread` | Extracts the text again from the stored files. Run it after changing how files are read, then `ledger --rebuild` while the site is unpublished. Takes `--only`. |
| `ledger` | Compares the stored copies and adds changes it has not recorded yet to `data/changes.json`. Also rewrites `data/policies.json`. |
| `ledger --rebuild` | Throws away the ledger and recomputes every entry from `data/state/`. For local use only. |
| `render` | Writes the website to `site/` from `data/changes.json`, `data/policies.json`, `reviews.json` and `config.json`. |
| `update` | What the daily run does: for each policy, load Internet Archive copies if none are stored, then fetch; then `ledger`; then `render`. Takes `--only`. |
| `health --days 3` | Exits 1 when any policy has not been read from the insurer within that many days. Reads `data/policies.json`, so run it after `update` or `ledger`. |

If you install the package in editable mode (`pip install -e .`) the same
commands are available as `policywatch <command>`. A regular install will not
work, because the program looks for `sources.json`, `config.json` and `data/`
next to the `policywatch/` folder.

## How fetching behaves

- Before reading an insurer's address, the program reads that site's
  `robots.txt`. A disallowed address is reported as `blocked` and is not read.
  If `robots.txt` cannot be read for any reason other than "not found", the
  site is treated as disallowed.
- Requests to one host are at least 1.5 seconds apart.
- Requests send the user agent
  `Mozilla/5.0 (compatible; gac-policy-watch/0.1)`.
- A copy is stored only if it looks like the policy. It must hold at least
  2,000 characters of text, mention the topic at least five times, and be no
  shorter than 40% of the previous stored copy. Anything else is reported as
  `suspect` and is never compared. Without this guard, a moved file or a login
  page would read as "the whole policy was deleted".

## How a change is detected

1. **Text.** A PDF is read by the position of its words
   (`policywatch/layout.py`), so that one table row is never run into the next.
   Where rows cannot be matched with confidence, the columns are read one after
   the other. Lines that repeat at the same height on many pages (running
   headers and footers) are dropped. An HTML page has its tags removed and its
   table rows kept apart. The text is then split into sentence-like units on sentence
   punctuation and bullets, so a document that was only re-typeset splits the
   same way.
2. **Versions.** Stored copies of one policy are put in time order. A copy
   whose text was seen before is skipped. So is a copy whose printed effective
   or review date is older than one already seen. Both happen when a cache or
   the Internet Archive serves an old copy under a new date.
3. **Alignment.** Each version is compared with the one before it
   (`policywatch/diff.py`). Sentences are aligned first. Inside each stretch
   that differs, the words are aligned. Words are compared in lower case on
   letters, digits and comparison signs only, so hyphenation, bullets and
   footnote marks never count as edits.
4. **Layout is cancelled.** An edit is dropped when it is the same words with
   different spacing or hyphenation, the same words in another order inside
   one stretch (a table that re-wrapped), or a passage of three or more words
   that was removed in one place and added word for word in another. Very
   short edits made of rule words such as "not", "or", "only", or a number are
   never dropped as a partial re-wrap. Inside a longer passage that moved, only
   the words that changed are kept.
5. **Sorting by section.** Each edit is given a kind by where it sits
   (`policywatch/sections.py`): `criteria` (coverage wording), `background`,
   `codes`, `references`, or `dates` (dates, revision history and
   boilerplate). Sections are found from headings such as "Coverage
   Rationale", "Clinical Evidence", "Applicable Codes" and "References". Code
   rows, citations and date lines are also recognized on their own wherever
   they sit. A contents menu or disclaimer near the top is not taken for a
   section, and the first sentence that states coverage ends an opening
   description. Text under a heading the program does not know counts as coverage
   wording, so the filter over-reports before it hides anything.
6. **What is kept.** Every edit is counted by kind. Only edits to coverage
   wording are quoted: at most 40 excerpts per change, with up to 60 words on
   each side of an edit and 12 words of context before and after. Context words
   are always in both copies. A removal and an addition share an excerpt only
   when they are alike. Nothing is quoted across the edge of a table row. Up to
   three entries added to the insurer's own revision history are kept as notes.
7. **Dating.** A change is dated by what the insurer printed on the new
   version: the effective date if it differs from the version before,
   otherwise the review date if that differs. Dates are read from the header
   of the document only, and are stored exactly as printed. When neither date
   moved, the change is dated by the two copies it falls between. When the two
   copies are more than 180 days apart, the site leads with that span, because
   versions in between may be missing.

If nothing is left after step 4, no change is recorded.

Some policies name the clinicians who wrote them. A name followed by a
credential is replaced with "[name removed]" before anything is quoted, because
people who provide this care are targets for harassment. The rule can miss an
unusual format, so look for names when you add a policy.

A policy that loses more than 60% of its text is held back once, as it may be
an error page. When a second read shows the same short text, it is accepted.

## Data files

| Path | Committed | What it holds |
| --- | --- | --- |
| `sources.json` | yes | The policies to read. |
| `reviews.json` | yes | Short summaries of double-checked changes, and who checked them. |
| `config.json` | yes | Site name, who runs it, public address, repository link, contact link. |
| `data/changes.json` | yes | The ledger: every recorded change. Append-only. In production the current copy is on the `data` branch. |
| `data/policies.json` | yes | One record per policy with its printed dates and last read. Also kept on the `data` branch. |
| `data/state/` | no | Private copies: each original file and its text. Ignored by git. Never published. |
| `site/` | no | The rendered website. Ignored by git. Rebuilt by `render`. |

### sources.json

A list of objects.

| Field | Meaning |
| --- | --- |
| `id` | Short, unique, lower case with hyphens. Used in file names, web addresses and change keys. Do not change it once published. |
| `insurer` | The insurer's name as shown on the site. |
| `title` | The policy's title, with its number if it has one. |
| `url` | The public address of the policy (PDF or HTML). |
| `topic` | `surgery` (the default) or `hormones`. Decides which table the policy is listed in. |
| `scope` | Optional. `mixed` marks a document that covers other conditions too, such as a drug policy with one gender dysphoria section. Only edits near the topic are then quoted; the rest are counted as `other`. |
| `skip` | Optional. A pattern for one passage to leave out, such as a sidebar that lists other policies. |
| `start`, `end` | Optional, for web pages. Patterns that mark where the policy's own text begins and ends, so an edit to the site's menu is not reported as an edit to the policy. |
| `note` | Optional. A sentence shown on that policy's page. |

### data/changes.json

A list of changes, newest first. Each entry has these fields.

| Field | Meaning |
| --- | --- |
| `key` | The entry's permanent name: the policy `id`, a hyphen, and the date the new copy was seen (`YYYYMMDD`). If two changes to one policy share a date, the later one uses the full timestamp. |
| `id`, `insurer`, `title`, `url` | Copied from `sources.json` when the entry was written. |
| `seen_ts` | Timestamp of the copy from after (`YYYYMMDDHHMMSS`, UTC). |
| `previous_ts` | Timestamp of the copy from before. |
| `origin` | Where the copy from after came from: `live` (the insurer) or `archive` (the Internet Archive). |
| `version_date` | `[label, date]` or `null`. The label is `effective` or `last reviewed`. The date is the text the insurer printed. `null` means no printed date tells the two versions apart. |
| `meta_before`, `meta_after` | The dates printed on each copy: `effective`, `last_review`, `next_review`. Each is the printed text or `null`. |
| `kind` | The most important kind with at least one edit, in this order: `criteria`, `background`, `codes`, `references`, `dates`, `other`. |
| `counts` | Number of edits of each kind. |
| `edits` | Excerpts of coverage wording. Each has `parts`, a list of `[mark, words]` where `=` is in both copies, `-` only in the older and `+` only in the newer; `edits`, how many edits it shows; and `row`, the first cell of the table row it comes from, or an empty string. |
| `notes` | Up to three passages added to the insurer's own revision history. |

The ledger is append-only. `ledger` adds entries whose `key` it does not hold
yet and never alters an entry that is already there. `ledger --rebuild`
recomputes everything from `data/state/` and can change or drop published
entries, so use it only on your own machine while developing.

### data/policies.json

A list with one object per policy: the fields from `sources.json`, plus:

| Field | Meaning |
| --- | --- |
| `meta` | Dates printed on the newest stored copy: `effective`, `last_review`, `next_review`. |
| `latest_ts` | Timestamp of the newest stored copy from any origin. |
| `last_ok_ts` | Timestamp of the last copy read from the insurer itself. |
| `check` | The last fetch attempt: `ts`, `status`, and `detail`. Status is `ok`, `suspect` (the page did not look like the policy), `blocked` (robots rules), or `failed` (network or HTTP error). |

### reviews.json

Empty for now. The first ten summaries left out meaningful edits and were
removed. A summary must cover every meaningful edit in its change.

An object keyed by change `key`. Each value has `checked` (the date of the
check, `YYYY-MM-DD`), `summary`, and `by`:

- `ai`: both copies were downloaded again, a second extraction confirmed that
  the key phrase is in one copy and missing from the other, and the summary was
  written with AI. The site says no person has read it.
- `person`: a person opened both copies and agreed with the summary. Use this
  only when that has happened.

### config.json

`site_name`, `run_by`, `site_url`, `repo_url`, `contact_url`. `run_by` is the
project name shown on the about page as running the site. The page says that it
does not name the person behind it. The environment variables
`SITE_URL`, `REPO_URL` and `CONTACT_URL` override the last three. `site_url`
is the public address, used for canonical links, the sitemap, feed links and
the 404 page. `repo_url` is the link to the source code. `contact_url` is
where readers report mistakes, as a web address or `mailto:` and an email address; if it is empty the site links to the
repository's issues page.

### data/state/

One folder per policy. Each stored copy is `<timestamp>.json` with `ts`,
`origin`, `length`, `fingerprint`, `units` (the text, split into sentence
units) and `text` (as extracted). `_last_check.json` holds the last fetch attempt. This folder holds the
insurers' full text. Do not commit it or share it.

## What the site contains

`render` writes plain files: a front page with an insurer search, a list of all
changes with a timeline and filters,
one page per change, a list of policies, one page per policy, an about page, a
data page, and a 404 page. It also writes an Atom feed for all changes and one
per policy, `data/changes.json`, `data/changes.csv`, `data/policies.json`,
`robots.txt`, and, when `site_url` is set, `sitemap.xml`. The data page defines every column of `changes.csv`.

The search boxes work in the browser. Other names and states that people type
for an insurer are in `_ALIASES` in `policywatch/site.py`; add one there when
you add a regional insurer.

## How it runs in production

Three GitHub Actions workflows live in `.github/workflows/`.

- `ci.yml` runs on every pull request and every push to `main`. It runs the
  tests and builds the site from the committed ledger. It reads nothing from
  any insurer.
- `pages.yml` runs on every push to `main`, and when started by hand. When
  `PAGES_ENABLED` is `true` it builds the site from the saved ledger (the
  `data` branch if it exists, otherwise `main`) and deploys it to GitHub
  Pages. It reads nothing from any insurer.
- `watch.yml` runs once a day at 13:23 UTC, and when started by hand. It takes
  the ledger from the `data` branch, restores `data/state/` from the Actions
  cache, runs `update`, commits `data/changes.json` and `data/policies.json`
  to the `data` branch, and saves `data/state/` back to the cache. It never
  pushes to `main`, and `data/state/` is never committed or uploaded.

When the repository variable `PAGES_ENABLED` is `true`, the daily run deploys
`site/` to GitHub Pages. Otherwise it attaches the site to the run as an
artifact and deploys nothing. The repository variables `SITE_URL`, `REPO_URL`
and `CONTACT_URL` are passed to the program as environment variables.

After publishing, the run fails if `health --days 3` found a policy that has
not been read. `docs/OPERATIONS.md` says what to do then.

## Add a policy

1. Find the insurer's own public address for the policy. It must be public (no
   login), stable (the same address serves each new version), and allowed by
   the site's `robots.txt`.
2. Add an object to `sources.json` with `id`, `insurer`, `title` and `url`.
3. Run `python3 -m policywatch.cli update --only <id>`.
4. Check the output line. `ok` means a copy was stored. `blocked` means robots
   rules disallow the address, so the policy cannot be added. `suspect` or
   `failed` means the address is wrong or the page is not the policy.
5. Open the policy's page on the local site. Check that the printed dates were
   found, and read a few of its recorded changes against the linked copies.
   Section headings are tuned to the first 16 documents. If background text
   or code tables show up as coverage wording, the new document's headings
   need adding to `policywatch/sections.py`, with a test.

## Write a summary

A summary says in plain words what a change did. Its `by` field tells readers
who confirmed it, so it must be true.

1. Open the change's page and download both copies from the links under
   "Compare the copies yourself".
2. Find the edited passage in each copy. Confirm that the removed words are in
   the copy from before and not in the copy from after, and that the added
   words are in the copy from after and not in the copy from before.
3. Add an entry to `reviews.json` under the change's `key`:

       "aetna-0615-20250920": {
         "checked": "2026-12-17",
         "by": "person",
         "summary": "Added a statement that Aetna considers nerve grafting for gender affirming breast surgery not medically necessary."
       }

4. Run `python3 -m policywatch.cli render` and read the result.

Rules for the summary:

- One or two sentences.
- Describe what the text now says or no longer says. Never interpret. Do not
  say who is affected, why the insurer did it, or whether it is good or bad.
- Use the policy's own terms. If a term is the insurer's and not neutral, say
  so ("what the policy calls ...").
- If you cannot confirm the edit in both copies, do not write a summary.

## Known limits

- A table that was re-arranged can still read as edits to coverage wording.
  The layout rules catch most cases, not all.
- An exact rollback is not reported. If an insurer returns to the precise text
  of an older version, the program treats it as a stale copy and skips it.
- Section headings are tuned to the first 16 documents. The
  others have had a lighter check, so background text may be filed under
  coverage wording more often there.
- Anthem's address serves a frozen 2023 copy. Anthem's current address has not
  been found, so no new Anthem changes will appear.
- Hormone coverage is thinner than surgery coverage. Several insurers publish
  no hormone policy, or publish it only at an address that changes with each
  version.
- In a rewritten section, a removed phrase can still be shown beside an added
  phrase that it did not become, when the two share wording.
- HCSC's address holds one dated version, so a newer one will not be noticed
  until the address is updated.
- An insurer's policy is not a member's plan.
- History from before the first daily read comes from Internet Archive copies.
  Those are sparse, so an older change is known only to fall between two
  copies unless the insurer printed a date.
- When the insurer prints no date, or changes the text without changing the
  date, the change is dated by the two copies it falls between.

## Copyright

The policies are the insurers' copyrighted documents. This project does not
republish them. Full text is kept only in `data/state/`, which git ignores.
The ledger and the site hold dates, counts, links, and short quoted excerpts
that show what changed. Those excerpts remain the property of the insurers and
are not covered by this project's license. See `NOTICE`.

If you represent an insurer and object to an excerpt, report it through the
contact link on the site's about page. `docs/OPERATIONS.md` describes how an
excerpt is taken down.

## Privacy

The website sets no cookies, runs no analytics, and makes no third-party
requests. Styles, the filter script and the icon are served from the site
itself. The filters on the changes page run in the reader's browser. There are
no accounts and no email list; readers follow changes through the Atom feeds.
The web host can see the same request details any web host sees.

## More

- `CONTRIBUTING.md`: how to propose a policy, report a wrong change, and run
  the tests.
- `docs/OPERATIONS.md`: the runbook for the daily run.
- `SECURITY.md`: how to report a security problem.
- `CHANGELOG.md`: what changed between versions.

## License

Code is licensed under the Apache License 2.0. See `LICENSE` and `NOTICE`.
Quoted policy excerpts belong to the insurers.
