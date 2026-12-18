#!/bin/sh
# app-token.sh — print a one-hour GitHub token for the project's GitHub App.
#
# Needs: APP_ID, and the App's private key in the file named by APP_KEY_FILE.
# The token can push to this repository only, and pushes made with it are
# credited to the App ("coverage-policy-watch-bot[bot]"), not to a person.
# Uses only sh, openssl and curl, so it runs anywhere.
set -eu
REPO="${REPO:-coverage-policy-watch/coverage-policy-watch}"
b64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }
now=$(date +%s)
header=$(printf '{"alg":"RS256","typ":"JWT"}' | b64url)
payload=$(printf '{"iat":%s,"exp":%s,"iss":"%s"}' "$((now - 60))" "$((now + 540))" "$APP_ID" | b64url)
signature=$(printf '%s.%s' "$header" "$payload" | openssl dgst -sha256 -sign "$APP_KEY_FILE" | b64url)
jwt="$header.$payload.$signature"
api() { curl -fsS -H "Authorization: Bearer $jwt" -H "Accept: application/vnd.github+json" "$@"; }
installation=$(api "https://api.github.com/repos/$REPO/installation" | sed -n 's/^  "id": \([0-9]*\),$/\1/p' | head -1)
[ -n "$installation" ] || { echo "the App is not installed on $REPO" >&2; exit 1; }
api -X POST "https://api.github.com/app/installations/$installation/access_tokens" \
  | sed -n 's/^  "token": "\(.*\)",$/\1/p'
