#!/usr/bin/env bash
# Checkout of the private app without a trace in the public log. actions/checkout prints "HEAD is now at <sha> <subject>":
# the subject line of a private commit. This one prints nothing about the commit.
# Repo and ref come from the event file (GitHub prints a step's env). Needs APP_REPO_PAT in env.
# usage: quiet-checkout.sh [folder, default app]   (run from the workspace; leaves no token in the folder's git config)
set -u
D="${1:-app}"
REPO=$(jq -r '.inputs.app_repo // ""' "$GITHUB_EVENT_PATH")
REF=$(jq -r '.inputs.ref // ""' "$GITHUB_EVENT_PATH")
REF="${REF:-HEAD}"
[[ "$REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || { echo "app_repo must be owner/name"; exit 1; }
[[ "$REF" =~ ^[A-Za-z0-9_][A-Za-z0-9_./-]*$ ]] || { echo "ref: branch, tag or full commit SHA"; exit 1; }
[ -n "${APP_REPO_PAT:-}" ] || { echo "APP_REPO_PAT missing"; exit 1; }
B64=$(printf 'x-access-token:%s' "$APP_REPO_PAT" | base64 | tr -d '\n')
echo "::add-mask::$B64"
mkdir -p "$D" && cd "$D" || exit 1
git init -q . > /dev/null 2>&1
OK=
for _ in 1 2 3; do
  git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $B64" fetch -q --no-tags --depth 1 "https://github.com/${REPO}.git" "$REF" > /dev/null 2>&1 && { OK=1; break; }
  sleep 5
done
[ -n "$OK" ] || { echo "app checkout failed: ref not found, or the token has no access"; exit 1; }
git checkout -q --detach FETCH_HEAD > /dev/null 2>&1 || { echo "app checkout failed"; exit 1; }
echo "app source ready"
