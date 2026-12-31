#!/usr/bin/env bash
#
# scripts/rebuild-answer-bank.sh: rebuild the portal assistant's answer bank on a branch, check it and push it.
#
#   scripts/rebuild-answer-bank.sh --branch NAME [--max-usd N]
#
# PAID: the build calls a model. Each run is capped at --max-usd (default 1). Only answers whose catalogue record
# changed are rewritten; the 14 of 2026-12-31 cost $0.23. When it is needed: CLAUDE.md section 3.6.
#
# Run it on your own computer (macOS or Linux), not inside the container, with Docker running. It
#   1. takes the branch from GitHub into a new folder; your pyvar copy is not touched;
#   2. runs `python -m assistant.bank build` and `check` in the claude-docker container, with the assistant's dev key
#      read from AWS there (never shown, never written to a file);
#   3. commits only portal/assistant/bank/ and pushes it to the same branch. It never merges anything.
# It stops at the first problem and pushes nothing then.
#
# Folders, if yours are elsewhere: DOCKER_DIR (default ~/claude-docker) and WORKTREES_DIR (default
# ~/projects/pyvar-worktrees, the folder claude-docker's compose file mounts at /workspace/pyvar-worktrees).
#
# Bash 3.2 (macOS) compatible. In 3.2 a failing ( ... ) does not end a `set -e` script, hence the explicit `|| stop`.
set -euo pipefail

DOCKER_DIR="${DOCKER_DIR:-$HOME/claude-docker}"
WORKTREES_DIR="${WORKTREES_DIR:-$HOME/projects/pyvar-worktrees}"
PYVAR_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BANK="portal/assistant/bank"
NAME="answer-bank-$(date +%Y%m%d-%H%M%S)-$$"
WORK="$WORKTREES_DIR/$NAME"
NOTHING="Nothing was pushed. Folder, if made: $WORK"
BRANCH=""
MAX_USD="1"

stop() { echo "STOPPED: $*" >&2; exit 1; }
usage() { echo "usage: scripts/rebuild-answer-bank.sh --branch NAME [--max-usd N]" >&2; exit 2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --branch) [ $# -ge 2 ] || usage; BRANCH="$2"; shift 2 ;;
    --max-usd) [ $# -ge 2 ] || usage; MAX_USD="$2"; shift 2 ;;
    *) usage ;;
  esac
done
[ -n "$BRANCH" ] || usage
case "$BRANCH" in
  master | main | plugins-release) stop "$BRANCH takes changes through a pull request only: name the pull request's branch." ;;
esac
[[ "$MAX_USD" =~ ^[0-9]+([.][0-9]+)?$ ]] || usage

trap 'echo "STOPPED. $NOTHING" >&2' ERR
command -v docker >/dev/null || stop "docker was not found. Start Docker, and run this outside the container."
[ -f "$DOCKER_DIR/docker-compose.yml" ] || stop "no docker-compose.yml in $DOCKER_DIR (set DOCKER_DIR)."

echo "1/3 Getting $BRANCH"
git -C "$PYVAR_DIR" fetch -q origin "refs/heads/$BRANCH"
START="$(git -C "$PYVAR_DIR" rev-parse FETCH_HEAD)"
mkdir -p "$WORKTREES_DIR"
git -C "$PYVAR_DIR" worktree add -q --detach "$WORK" "$START"

echo "2/3 Building in the container, at most \$$MAX_USD (a few minutes)"
read -r -d '' INSIDE <<'INNER' || true
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/bank-deps
python3.11 -m pip install -q --disable-pip-version-check --target /tmp/bank-deps \
  "$(grep '^anthropic==' scripts/assistant_eval/requirements.txt)" pydantic pydantic-settings structlog
if python3.11 -m assistant.bank check >/dev/null; then echo "The answers are already up to date."; exit 0; fi
KEY="$(aws secretsmanager get-secret-value --region eu-west-1 --secret-id pyvar/dev/anthropic-api-key \
  --query SecretString --output text)"
[ -n "$KEY" ] || { echo "The key in AWS is empty."; exit 1; }
env -u ANTHROPIC_AUTH_TOKEN -u ANTHROPIC_BASE_URL ANTHROPIC_API_KEY="$KEY" \
  python3.11 -m assistant.bank build --max-usd "$BANK_MAX_USD"
python3.11 -m assistant.bank check
INNER
(cd "$DOCKER_DIR" && docker compose run --rm -T -e "BANK_MAX_USD=$MAX_USD" -w "/workspace/pyvar-worktrees/$NAME" \
  --entrypoint bash claude -c "$INSIDE" </dev/null) || stop "the build or its check failed. $NOTHING"

echo "3/3 Checking and pushing"
cd "$WORK"
CHANGED="$(git status --porcelain --untracked-files=all)"
if [ -z "$CHANGED" ]; then
  echo "Nothing to push."
else
  if echo "$CHANGED" | cut -c4- | grep -v "^$BANK/" >/dev/null; then
    git status --short
    stop "a file outside $BANK changed. $NOTHING"
  fi
  git add "$BANK"
  git commit -q -m "build(assistant): rebuild the answer bank for the changed catalogue records"
  git push -q origin "HEAD:refs/heads/$BRANCH"
  echo "PUSHED $(git rev-parse --short HEAD) to $BRANCH"
fi
trap - ERR
cd "$PYVAR_DIR"
git worktree remove "$WORK" || echo "The folder $WORK can be deleted by hand."
