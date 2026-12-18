# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Corrections to published ledger entries and excerpt takedowns are also noted
here, under the heading "Ledger corrections" of the version in which they
happened. See `docs/OPERATIONS.md`.

## 0.1.0 - Unreleased

### Added

- A `pages` workflow that publishes the site from the saved ledger on every
  push to `main` and after each daily read, without reading any insurer.
- The daily read runs as a scheduled task in AWS (`ops/`), keeps the private
  copies in a private bucket, and pushes the ledger as a GitHub App.
- Search in everyday words: "top surgery" also finds mastectomy, and "puberty
  blockers" finds the drug names. The search box says a match is not coverage.
- "Mentions" labels on each change (age or minors, letters or assessments,
  states, and kinds of care), a filter by them, and a `labels` column in the
  downloads. They look only at the changed words and never say what a change
  does.
- "Cite the copies" on each change and policy page, with a copy button. It
  cites the insurer's documents and archive copies, not this site.
- "Which version on a date?" on each policy page. It says "not known" before
  the oldest copy, after the last read, and between versions.

- Daily reading of 67 public insurer medical policies on gender-affirming
  care, listed in `sources.json`.
- Fetching that honors each site's `robots.txt`, waits 1.5 seconds between
  requests to one host, and reports a blocked, failed or suspect read without
  stopping the run.
- A guard that refuses to store a page that does not look like the policy or
  that shrank by more than 60%.
- Text extraction from PDF (through `pdftotext`) and HTML, reading tables row by
  row, with running headers and footers removed.
- Private copies of each file and its text in `data/state/`, ignored by git.
- Backfill of older copies from the Internet Archive.
- Word-level comparison that ignores re-wrapped tables, hyphenation changes
  and moved passages.
- Sorting of edits by section: coverage wording, background text, billing
  codes, references, and dates and boilerplate.
- Dating of each change by the insurer's printed effective or review date,
  with a fallback to the two copies the change falls between.
- An append-only ledger of changes in `data/changes.json` and a policy list in
  `data/policies.json`.
- Hormone and puberty suppression policies, with only the edits near that
  wording quoted from documents that cover other conditions too.
- Names of clinicians are removed from quoted text.
- Support for short summaries in `reviews.json`. None are published: ten early
  ones left out meaningful edits and were removed.
- Insurer and policy search boxes, "What to do next" on change and policy pages,
  a timeline that filters the change list, and a data dictionary.
- Search across quoted text, spans in place of one date when two copies are far
  apart, and a line on each policy page saying where its history starts.
- A static website: front page, change list with filters, a page per change, a
  page per policy, about, data and 404 pages, Atom feeds, JSON and CSV
  downloads, `robots.txt` and a sitemap. No cookies, analytics or third-party
  requests.
- Commands `fetch`, `backfill`, `reread`, `ledger`, `render`, `update` and
  `health`.
- Site settings in `config.json`, with `SITE_URL`, `REPO_URL` and
  `CONTACT_URL` environment overrides.
- GitHub Actions workflows: `ci` (tests and a site build on every pull
  request and push to `main`) and `watch` (the daily read, the ledger on the
  `data` branch, and the GitHub Pages deploy when `PAGES_ENABLED` is `true`).
- Project documents: README, contributing guide, security policy, code of
  conduct, operations runbook and launch checklist.
- `Makefile` and `pyproject.toml`.

### Removed

- The `watch` GitHub Actions workflow. In a public repository its cache of
  private policy copies could be read by workflows from pull requests.
