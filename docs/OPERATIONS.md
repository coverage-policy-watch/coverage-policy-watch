# Operations

A runbook for the person who keeps Coverage Policy Watch running.

Words used here:

- **Ledger**: `data/changes.json`, the list of recorded changes, and its
  companion `data/policies.json`.
- **Private store**: `data/state/`, the full-text copies of each policy. It is
  never committed and never published.
- **Data branch**: the `data` branch of the repository. It holds only the two
  ledger files and shares no history with `main`.

## What the daily run does

The daily read runs in the project's AWS account, not on GitHub: a scheduled
task starts at 13:23 UTC each day. `ops/README.md` says how it is set up and
how to start it by hand. It runs `ops/daily.sh` from `main`, which:

1. Replaces `data/changes.json` and `data/policies.json` with the copies on
   the data branch, if that branch exists. On the very first run it starts
   from the copies on `main`.
2. Restores the private store from a private, versioned S3 bucket. If the
   bucket holds no copies at all, the run stops rather than rebuild them.
3. Runs `python3 -m policywatch.cli update`. For each policy this:
   - loads Internet Archive copies if the private store holds none for it;
   - reads the policy from the insurer, honoring `robots.txt` and waiting 1.5
     seconds between requests to one host;
   - stores the copy if it looks like the policy, and records the result
     (`ok`, `suspect`, `blocked` or `failed`).

   Then it adds any new changes to the ledger.
4. Runs `health --days 3` and remembers the result.
5. Commits the two ledger files to the data branch, if they changed, and
   pushes them as the project's GitHub App (`coverage-policy-watch-bot`), so
   no person is named on the push.
6. Saves the private store back to the bucket.
7. Ends with a failure if step 4 found a problem. A failed run sends an email
   to the project address. The ledger is already published by then.

After pushing, the task tells GitHub the ledger changed (a `ledger-updated`
repository dispatch). That starts the `pages` workflow, which builds the site
from the ledger and deploys it. The `pages` workflow also runs on every push
to `main`, and can be started by hand from the Actions tab.

The private store never goes to GitHub: not to the repository, not to an
artifact, and not to the Actions cache. A public repository's cache can be
read by workflows from pull requests.

One failed policy does not stop the others. A policy that cannot be read keeps
its last published facts, and the site's front page and policies page say that
it has not been read and since when.

## When `health` fails for a policy

`health` fails when a policy has not been read from the insurer for more than
3 days, or has never been read. Read the run's log in the log group
`/coveragepolicywatch/daily`. The lines after `== health` name each policy
and give the detail from the last attempt. The lines after `== read` show the
status for every policy.

What each status means:

| Status | Meaning |
| --- | --- |
| `ok` | The policy was read and stored. |
| `suspect` | A page came back, but it no longer looks like the policy. It has under 2,000 characters of text, or mentions the topic fewer than five times, or it shrank by more than 60% from the last stored copy. Nothing was stored or compared. |
| `blocked` | The site's `robots.txt` disallows the address, or `robots.txt` could not be read. |
| `failed` | A network error or an HTTP error such as 404 or 403. |

Steps:

1. Open the policy's address from `sources.json` in a browser.
2. If the policy loads and looks right, the failure may be passing (a
   timeout, or the site refusing the reader). Start the daily task by hand once.
   If it keeps failing only from AWS, the insurer may be refusing
   automated readers. Do not work around that. Leave the policy marked as
   unread.
3. If the address shows an error, a login page, or a different document, the
   policy has moved. Find the new address on the insurer's policy index.
   Check that it is public, stable, and allowed by `robots.txt`. Change `url`
   for that entry in `sources.json` through a pull request. Keep the same
   `id`, so the policy's history and its page address stay the same.
4. If the status is `blocked`, read the site's `robots.txt`. If the insurer
   now disallows the address, respect it. Do not change the user agent or
   remove the check. Add a `note` to the policy in `sources.json` that says
   the insurer no longer allows automated reading, so the policy's page
   explains why it is stale.
5. If the status is `suspect` with "shrank from", and the browser shows that
   the insurer really did cut the policy to under 40% of its old length, the
   guard is blocking a real change. See "A real large cut" below.
6. If the policy has been withdrawn for good, add a `note` saying so. The run
   will keep failing `health` for that policy until it is removed from
   `sources.json`. Removing it takes its page off the site but leaves its
   ledger entries and their pages in place.

After a fix lands on `main`, start the daily task by hand and check that the
policy reads `ok`.

Note about a new address: links to older copies on change pages are built
from the address stored in each ledger entry, so old entries keep pointing at
Internet Archive copies of the old address. That is correct.

### A real large cut

The shrink guard compares against the last stored copy. If an insurer truly
replaces a long policy with a much shorter one, every read is `suspect` and
the change is never recorded. There is no flag to override the guard. Confirm
the cut by hand in a browser first. Then the choices are a code change that
lets a named policy through once, or removing that policy's stored copies so
the short version becomes the new baseline (which records no change). Either
way, write down what happened in `CHANGELOG.md` and in a `note` on the policy.

## If the private store is lost

The bucket keeps old versions of each file for 30 days, so a bad save can be
undone by restoring earlier versions. If the store is gone entirely, the daily
run stops instead of rebuilding it, because a rebuild from the Internet
Archive takes longer than a scheduled run should and needs checking.

To rebuild, on your own machine with no `data/state/`, take the ledger from
the data branch and run `python3 -m policywatch.cli update`. For each policy
it loads Internet Archive copies from the start of the previous calendar year
on, then reads the live policy and compares as usual. Copy `data/state/` to
the bucket's `state/` folder, then check the result as below before the next
run publishes it.

- Published ledger entries are untouched. `ledger` only adds entries whose key
  it does not hold.
- `data/policies.json` keeps each policy's last published dates and last-read
  time if no copy can be stored.
- If the Internet Archive has no usable copy of a policy, there is nothing to
  compare with on that run. The first live read becomes the baseline. A change
  made between the last published read and that new baseline is missed.

Check after a recovery run: the same real change can be recorded a second time
under a new key. Keys are built from the date the newer copy was captured. A
change first seen in a live read on one day can be found again between two
archive copies captured on other days. Compare the run's new entries with
recent entries for the same policy. If one is a duplicate, handle it as a
wrong entry (next section).

For deeper history than one year, run
`python3 -m policywatch.cli backfill --since 2024` before `update`.

Do not run `ledger --rebuild` to recover. It discards the published ledger and
recomputes it from whatever the store now holds, which can change or drop
entries that readers have already seen.

## Correct a wrong published entry

Entries are append-only by design. The software never edits or removes an
entry once it is in the ledger, so that what readers saw stays on the record.
A correction is a deliberate manual act, and it is written down.

First choose the lightest fix that is true.

**Option 1: add a summary.** If the entry is real but its
quoted edits mislead (for example, a table that only moved), add an entry for
its key to `reviews.json` on `main`. The summary should say plainly what the
check found, such as "No coverage wording changed. A table was re-arranged."
Lists then show the summary in place of the software's quoted edits, and the
change's page shows the summary above them. This needs no ledger edit.

**Option 2: edit the ledger on the data branch.** Use this when the entry
itself is wrong: a wrong date, edits quoted from the wrong copy, a duplicate.

1. Check out the data branch in a separate folder:

       git fetch origin data
       git worktree add ../policy-watch-data origin/data

2. Edit `data/changes.json` there. Find the entry by its `key`.
   - To fix a field, change only that field.
   - To withdraw an entry, keep the entry and its `key`. Empty its `edits` and
     `notes` lists. Its page will then read "None" under "Edits to coverage
     wording". Do not delete the entry. The daily run still holds the
     copies it was computed from, so a deleted entry is found again and added
     back on the next run. An entry whose key is present is left alone.
   - Keep the file valid JSON. Do not reorder or reformat other entries.
3. Commit with a message that names the key and the reason, and push to the
   data branch.
4. If the entry was withdrawn, add a summary for its key in `reviews.json` on
   `main` that says so in neutral words, so its page explains itself.
5. Record the correction in `CHANGELOG.md` under "Ledger corrections": the
   key, the date, what was changed, and why.
6. Start the `pages` workflow by hand from the Actions tab. It publishes the
   corrected site. The next daily run starts from the edited ledger.

If the mistake came from a rule in the code, fix the rule and add a test.
Fixing the rule does not change entries already published. Old entries are
corrected only by the steps above.

The copy of the ledger on `main` is the starting point for a first run and for
`ci`. It is not what the daily run publishes once the data branch exists. If
you want `main` to match, copy the corrected file there through a pull
request.

## Take down an excerpt if an insurer objects

The site quotes short excerpts to report what changed. If an insurer objects
to one, take it down first and discuss afterward.

1. Find the entry's `key`. It is the last part of the change page's address.
2. Check out the data branch as in the section above.
3. In that entry in `data/changes.json`, remove the quoted text: set `edits`
   to `[]`. If the objection covers the lines quoted from the insurer's
   revision history, set `notes` to `[]` too. Leave `key`, the dates, `counts`
   and the links in place. Dates, counts and links are facts, not the
   insurer's text.
4. If `reviews.json` has a summary for that key, read it again. A summary is
   the project's own words and normally stays. If it quotes the policy,
   reword it.
5. Commit, push to the data branch, and start the `pages` workflow by hand.
   It renders the site from the edited ledger. The change's page keeps
   its dates, its edit counts and its links to both copies. Under "Edits to
   coverage wording" it then says the quoted text is not shown. If a person has checked both copies,
   add a summary for the key in `reviews.json` so the page explains itself.
   The downloads `data/changes.json` and `data/changes.csv` on the site are
   written from the same ledger, so the text leaves them too.
6. Check the live change page, the changes list, the front page, the policy's
   page and the downloads for the removed words.
7. Note the takedown in `CHANGELOG.md` under "Ledger corrections": the key and
   the date. Do not repeat the removed text there.

Things to know:

- The text stays in the git history of the data branch, and the Internet
  Archive may have saved the page. If the insurer asks for more than removal
  from the live site, that needs a separate decision by the owner.
- Never run `ledger --rebuild` afterward. It would compute the excerpt again.
- To stop quoting a policy altogether, the lasting fix is to remove it from
  `sources.json`.

## Rotate the public address

Use this when the site moves, for example from the default GitHub Pages
address to a custom domain.

1. Set up the new address. For a custom domain, add it under Settings, Pages
   and wait for the certificate.
2. Change the repository variable `SITE_URL` to the new address, with
   `https://` and no trailing slash. (For local builds the same value is
   `site_url` in `config.json`, or the `SITE_URL` environment variable.)
3. Start the `pages` workflow by hand.
4. Check on the new address: the front page, one change page, `feed.xml`,
   `sitemap.xml`, `robots.txt`, and a made-up address to see the 404 page.

What depends on `SITE_URL`: canonical links on every page, `sitemap.xml` and
the sitemap line in `robots.txt`, links inside the Atom feeds, and all links
and styles on the 404 page. Links between ordinary pages are relative and do
not depend on it. If `SITE_URL` is empty, no sitemap is written, feed entries
carry no links, and the 404 page points at the root of the host, which is
wrong for a site served from a sub-path such as
`https://<owner>.github.io/<repository>`.

For readers: feed entry IDs do not contain the address, so feed readers will
not show old changes as new. People subscribed at the old feed address keep
receiving updates only if the old address redirects. GitHub Pages redirects
its default address to a custom domain once one is set. For any other move,
leave a notice at the old address for as long as you can.

If the repository itself moves, also update `REPO_URL`, and `CONTACT_URL` if
it points at the repository.

## Routine checks

- A failure email from the daily task means a policy has gone unread, or the
  run itself broke. Read the log group `/coveragepolicywatch/daily`.
- Read each new ledger entry when it appears. If it is a real change to
  coverage wording, check both copies and write a summary in `reviews.json`.
- When a new entry is only a table that moved, improve the layout rules in
  `policywatch/diff.py` with a test, and use Option 1 above for the entry.

## After changing how files are read

The private store keeps each original file, so old and new copies can be read
the same way. Run `python3 -m policywatch.cli reread`. If you skip this, every
difference between the old and new reading is reported as a change by the
insurer.

Once the site is public, do not follow it with `ledger --rebuild`, because that
rewrites published entries. Correct wrong entries one at a time instead. If the
store in the bucket was made before a change like this, run `reread` on a
copy of it, copy it back, start the daily task by hand, and compare its new entries with the linked copies.
