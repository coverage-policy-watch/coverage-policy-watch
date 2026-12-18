# Contributing

Thank you for helping. This project is small and has two firm rules. Please
read them first.

## Two rules

1. **Summaries describe and never interpret.** A summary in `reviews.json`
   says what words were added or removed. It does not say who is affected, why
   the insurer made the change, or whether the change is good or bad.
2. **Full policy text is never committed.** The policies are the insurers'
   copyrighted documents. Stored copies live in `data/state/`, which git
   ignores. Do not commit that folder, do not paste whole policies or long
   passages into issues, pull requests, tests or fixtures, and do not attach
   policy files. Tests use short made-up text.

## Propose a policy

Open an issue with:

- the insurer's name and the policy's title and number;
- the insurer's own public address for the policy.

A policy can be added only when all of these are true:

- The address is public. No login, no form.
- The address is stable. The same address serves each new version.
- The site's `robots.txt` allows reading it.
- It sets coverage criteria for gender-affirming care: surgery, hormones or
  puberty suppression. If it covers other conditions too, set `scope` to
  `mixed`.

To add it yourself, follow "Add a policy" in `README.md`. Include in the pull
request the output line from `update --only <id>` and a note that you read a
few of the recorded changes against the linked copies.

## Report a wrong change

Open an issue and include:

- the address of the change's page, or its key (for example
  `aetna-0615-20250920`);
- what is wrong: the quoted words are not in the linked copy, a table that
  only moved is shown as an edit, the date is wrong, or an edit is filed under
  the wrong kind;
- where to look in each copy (page or section heading).

Quote only the few words needed to show the problem.

Published ledger entries are not edited in the normal course of work. A wrong
entry is handled as described in `docs/OPERATIONS.md`. If the cause is a rule
in the code, the fix should come with a test so later entries are right.

## Write a summary

Follow "Write a summary" in `README.md`. Set `by` to `person` only if you
opened both copies and confirmed the words yourself, and say so in the pull
request.

## Set up and run tests

You need Python 3.12 or newer and `pdftotext` from poppler. There is nothing
to install from PyPI.

    python3 -m unittest discover -s tests

or `make test`. The tests need no network.

To see your change on the site:

    python3 -m policywatch.cli render
    python3 -m http.server 8765 --directory site

`render` works from the committed `data/*.json` files, so you can preview the
site without fetching anything.

## Code changes

- Standard library only. Please do not add dependencies.
- Keep network code in `policywatch/net.py` and keep the rest testable
  offline.
- A change to how text is split, compared or sorted into sections needs a
  test in `tests/` built from short made-up text.
- Fetching must keep honoring `robots.txt` and the wait between requests.
- Do not add cookies, analytics, or third-party requests to the site.
- Use American English and plain words in code, comments and site text.
- Do not run `ledger --rebuild` and commit the result. The ledger is
  append-only.

## Conduct

By taking part you agree to follow `CODE_OF_CONDUCT.md`.

## License

Contributions are accepted under the Apache License 2.0, the same license as
the project.
