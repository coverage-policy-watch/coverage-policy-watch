# Launch checklist

Things only the owner can decide or do before the site goes public. Work from
the top down.

## Decide

- [x] Fix accuracy problems A1 to A10 in `docs/USER-RESEARCH-2026-12-17.md`. Done December 17, 2026.
- [x] Decide who the site says runs it: the project name and a contact address, no person's name (December 17, 2026).
- [x] Create a project email address with no personal name in it: hello@coveragepolicywatch.org, set as `contact_url` (December 17, 2026). Any address at coveragepolicywatch.org is forwarded once Amazon has verified the domain and the forwarding address. Replies sent from a personal mailbox still show that address.
- [x] Register a web address: coveragepolicywatch.org, registered December 17, 2026, with the owner's details hidden from public lookup.
- [x] Create the GitHub organization `coverage-policy-watch` on the free plan, with no public members, contact hello@coveragepolicywatch.org, and the name and website filled in (December 17, 2026). Its default Pages address is coverage-policy-watch.github.io.
- [x] Set the repository's commit author to the project, unsigned: `git config user.name "Coverage Policy Watch"`, `git config user.email hello@coveragepolicywatch.org` and `git config commit.gpgsign false`, inside the repository only (December 17, 2026). Commits signed with a key on a personal GitHub account would show that account as the signer. A fresh clone needs these three lines again. No file in the project has one now, but the account that owns the repository, the default GitHub Pages address and the commit author would. If `contact_url` is empty, the site's contact link goes to that repository.
- [ ] Read "What to do next" on a change page. It is general advice and nobody with legal training has checked it.
- [ ] Try one change page with a screen reader.
- [ ] Have a person compare at least ten changes, from different insurers, with both copies.
- [ ] Confirm the name "Coverage Policy Watch".
- [ ] Confirm the Apache-2.0 license.
- [ ] Decide whether to keep the site free of analytics (it ships with none).
- [ ] Decide whether to tell the Trans Health Project that the site exists.

## Set up the repository

- [x] Create the GitHub repository, private first: coverage-policy-watch/coverage-policy-watch (December 17, 2026).
- [x] Make the repository public, so GitHub's free plan can serve Pages (December 17, 2026).
- [x] Point coveragepolicywatch.org at GitHub Pages (A, AAAA and `www` records in Route 53) and verify the domain for the organization.
- [x] Set the repository variables `SITE_URL` (`https://coveragepolicywatch.org`), `REPO_URL`, `CONTACT_URL` and `PAGES_ENABLED` (`true`).
- [x] Turn on GitHub Pages with the source set to GitHub Actions and the custom domain coveragepolicywatch.org. The `pages` workflow publishes from the saved ledger on each push to `main` and after each daily read.
- [x] Move the daily read to AWS (`ops/README.md`), with the GitHub App `coverage-policy-watch-bot` making the pushes (December 18, 2026).
- [ ] Confirm the failure-alert subscription: click the link in the "AWS Notification - Subscription Confirmation" email sent to hello@coveragepolicywatch.org.
- [x] Turn on private vulnerability reporting.

## Check the content

- [ ] Optional: write summaries in `reviews.json` for the most important changes. Each must cover every meaningful edit and be read by a person.
- [ ] Read the about page and the footer on the built site once more.

## Go public

- [ ] Before going public, set Actions to require approval for workflow runs from all outside collaborators (Settings, Actions, General). The private policy copies live in the Actions cache, and an unapproved fork pull request could read them.
- [ ] Make the repository public.
- [ ] Watch the first three daily runs: each policy's status, the new ledger entries, and the deployed site.
