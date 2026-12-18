# The daily read in AWS

The daily read runs as a scheduled task in the project's own AWS account
(us-east-1). It reads the policies, pushes the ledger to the `data` branch,
and asks GitHub to publish the site. `docs/OPERATIONS.md` describes what each
run does and what to do when one fails.

Why AWS and not GitHub Actions: the private full-text copies of the policies
(`data/state/`) must stay private, and the Actions cache of a public repository
can be read by workflows from pull requests. Pushes from the task are made as
the project's GitHub App, so no person's account is named on them.

## Files

| File | What it is |
| --- | --- |
| `aws-setup.sh` | Creates or updates everything below. Safe to run again. |
| `daily.sh` | What each run does. The task clones `main` and runs it. |
| `app-token.sh` | Prints a one-hour token for the GitHub App. Needs `sh`, `openssl` and `curl`. |

## What `aws-setup.sh` creates

- A private, versioned S3 bucket `coveragepolicywatch-state-<account>` that
  holds `data/state/` under `state/`. Old versions are kept for 30 days.
- The log group `/coveragepolicywatch/daily` (kept 90 days).
- An ECS cluster `coveragepolicywatch` and a Fargate task definition
  `coveragepolicywatch-daily` (ARM, 0.5 vCPU, 1 GB). The task uses the stock
  `python:3.12-slim` image from the Amazon ECR Public Gallery and installs
  `pdftotext`, `git`, `curl` and the AWS CLI when it starts, so there is no
  image to build or keep up to date. A run stops after 2 hours.
- Roles: one for starting the task, one for the task itself (read and write
  the bucket's `state/` folder, read the GitHub App parameters), one for the
  scheduler (start that task only).
- A security group that allows outbound traffic only.
- An EventBridge Scheduler schedule `coveragepolicywatch-daily` at 13:23 UTC.
- With `ALERT_EMAIL` set: an SNS topic that emails that address, an
  EventBridge rule that sends to it when a run ends with a non-zero exit code,
  and a CloudWatch alarm that sends to it when no run has succeeded for 26
  hours (each successful run records the metric
  `CoveragePolicyWatch/DailyReadSucceeded`). The alarm also catches a run that
  never started. The address must confirm the subscription once. The
  emailed link opens an AWS page with a "Confirm subscription" button; opening
  the link alone does not confirm it. Check with `aws sns list-subscriptions`:
  a confirmed one shows a full ARN, not `PendingConfirmation`.

The GitHub App's id and private key are stored by hand in SSM Parameter Store
as `/coveragepolicywatch/github-app/id` and
`/coveragepolicywatch/github-app/private-key` (SecureString). The App,
`coverage-policy-watch-bot`, is installed on this repository only, with read
and write access to contents and workflows.

## Start a run by hand

`aws-setup.sh` prints the exact `aws ecs run-task` command at the end. Watch
the run in the log group `/coveragepolicywatch/daily`.

## Pause the daily read

In the AWS console, open EventBridge, Schedules, `coveragepolicywatch-daily`,
and disable it. Running `aws-setup.sh` again enables it.

## Push to this repository without naming a person

Pushes made with a personal account show that account on the repository's
public activity and on the workflow runs they start. To push as the App:

    APP_ID=<id> APP_KEY_FILE=<key file> sh ops/app-token.sh

prints a token. Use it for one push with
`git -c http.https://github.com/.extraheader="AUTHORIZATION: basic <base64 of x-access-token:TOKEN>" push`.

## Cost

A run takes a few minutes of a 0.5 vCPU Fargate task. With S3 storage of
about 120 MB, logs and the schedule, the total is expected to be well under a
dollar a month.
