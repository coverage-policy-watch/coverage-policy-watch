#!/bin/sh
# daily.sh — the daily read, as run by the scheduled task in AWS.
#
# The task starts from a stock Python image, installs pdftotext, git, curl and
# the AWS CLI, clones this repository's main branch, and runs this script.
# See ops/README.md for how the task is set up.
#
# Order matters, and follows the old GitHub Actions workflow:
#   1. take the ledger from the `data` branch (or keep main's on the first run);
#   2. restore the private policy copies (data/state) from the private bucket;
#   3. read every policy and update the ledger (`update`);
#   4. commit the two ledger files to `data` and push them as the GitHub App;
#   5. only then save the private copies back to the bucket, so the copies
#      are never ahead of the published ledger;
#   6. exit non-zero if a policy has not been read for 3 days, which raises
#      the failure alert.
# After the push it sends a `ledger-updated` dispatch, which starts the
# `pages` workflow from main; that workflow publishes the site.
#
# Environment: STATE_BUCKET, APP_ID_PARAM, APP_KEY_PARAM, and optionally REPO.
set -eu
REPO="${REPO:-coverage-policy-watch/coverage-policy-watch}"
BOT_NAME="coverage-policy-watch-bot[bot]"
BOT_EMAIL="370517163+coverage-policy-watch-bot[bot]@users.noreply.github.com"
cd "$(dirname "$0")/.."

echo "== ledger"
if git ls-remote --exit-code --heads origin refs/heads/data >/dev/null; then
  git fetch --no-tags --depth=1 origin "+refs/heads/data:refs/remotes/origin/data"
  for file in data/changes.json data/policies.json; do
    if git cat-file -e "origin/data:$file" 2>/dev/null; then
      git show "origin/data:$file" > ledger.tmp && mv ledger.tmp "$file"
      echo "took $file from the data branch"
    fi
  done
  DATA_EXISTS=true
else
  rc=$?
  [ "$rc" -eq 2 ] || { echo "could not ask whether the data branch exists (git exit $rc)" >&2; exit "$rc"; }
  echo "no data branch yet; starting from the ledger on main"
  DATA_EXISTS=false
fi

echo "== private copies"
mkdir -p data/state
aws s3 sync "s3://$STATE_BUCKET/state/" data/state/ --only-show-errors
echo "$(find data/state -name '*.json' | wc -l) stored copies"
[ "$(find data/state -name '*.json' | wc -l)" -gt 0 ] || {
  echo "the private copies are missing; refusing to rebuild them from scratch here" >&2
  exit 3
}

echo "== read"
python3 -u -m policywatch.cli update

echo "== health"
health=0
python3 -m policywatch.cli health --days 3 || health=$?

echo "== publish the ledger"
umask 077
key="$(mktemp)"
aws ssm get-parameter --name "$APP_KEY_PARAM" --with-decryption --query Parameter.Value --output text > "$key"
APP_ID="$(aws ssm get-parameter --name "$APP_ID_PARAM" --query Parameter.Value --output text)"
token="$(APP_ID="$APP_ID" APP_KEY_FILE="$key" REPO="$REPO" sh ops/app-token.sh)"
rm -f "$key"
auth="$(printf 'x-access-token:%s' "$token" | openssl base64 -A)"
tree="$(mktemp -d)/data"
if [ "$DATA_EXISTS" = true ]; then
  git worktree add -B data "$tree" origin/data
else
  git worktree add --detach "$tree"
  git -C "$tree" checkout --orphan data
  git -C "$tree" rm -rf --quiet .
fi
mkdir -p "$tree/data"
cp data/changes.json data/policies.json "$tree/data/"
git -C "$tree" -c user.name="$BOT_NAME" -c user.email="$BOT_EMAIL" add data/changes.json data/policies.json
if git -C "$tree" diff --cached --quiet; then
  echo "the ledger did not change"
else
  git -C "$tree" -c user.name="$BOT_NAME" -c user.email="$BOT_EMAIL" -c commit.gpgsign=false \
    commit -q -m "data: daily read $(date -u +%Y-%m-%dT%H:%MZ)"
  git -C "$tree" -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $auth" \
    push -q "https://github.com/$REPO.git" HEAD:refs/heads/data
  echo "pushed the ledger to the data branch"
  # Pushes to `data` start no workflow (that branch holds no workflow files),
  # so ask GitHub to run `pages` from main.
  curl -fsS -X POST -H "Authorization: Bearer $token" -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/$REPO/dispatches" -d '{"event_type":"ledger-updated"}'
  echo "asked GitHub to publish the site"
fi

echo "== save private copies"
aws s3 sync data/state/ "s3://$STATE_BUCKET/state/" --only-show-errors

if [ "$health" -ne 0 ]; then
  echo "at least one policy has not been read for 3 days (health exit $health)" >&2
  exit 1
fi
# The heartbeat: an alarm emails the project if this metric is missing for
# 26 hours, which also catches runs that never started.
aws cloudwatch put-metric-data --namespace CoveragePolicyWatch \
  --metric-name DailyReadSucceeded --value 1 --unit Count
echo "done"
