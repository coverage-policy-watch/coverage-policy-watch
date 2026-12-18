# Security

## Report a problem

Please report security problems privately. Do not open a public issue.

Use the repository's private vulnerability reporting: open the repository's
**Security** tab and choose **Report a vulnerability**. The report goes only to
the maintainer.

Include what you found, how to reproduce it, and what you think the effect is.

## What counts

- A way to make the fetcher read addresses it should not, ignore `robots.txt`,
  or skip the wait between requests.
- A way for text from a fetched policy to run as script or markup on the
  published site.
- A way for the daily run to publish the private full-text copies in
  `data/state/`.
- A problem in the workflows that could expose repository secrets or let
  someone alter the published ledger.

## What does not

- A wrong or missing change on the site. Report that as a normal issue. See
  `CONTRIBUTING.md`.
- The site's lack of accounts, cookies or analytics. That is by design.

## Supported versions

Only the latest version on the default branch is supported.
