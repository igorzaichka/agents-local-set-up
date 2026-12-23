#!/usr/bin/env bash
# In-container entry, baked into the image as /usr/local/bin/sandbox-entry (the clone cannot replace it).
# usage: sandbox-entry sync (bundle on stdin) | status | bundle | run PROMPT | check | shell | progress (stream-json on stdin)
# /work is the named volume: repo/ = the clone, home/ = HOME. SANDBOX_WORK moves it (test seam).
set -euo pipefail
work="${SANDBOX_WORK:-/work}"
repo="$work/repo"
die() { echo "refusing: $*" >&2; exit 2; }

# One readable line per event; a line of any other shape is skipped, never fatal.
progress() {
  jq --unbuffered -rR 'fromjson? | try (
    if .type == "assistant" then
      .message.content[]? | if .type == "tool_use" then
        "> \(.name) \(.input | (.command? // .description? // .file_path? // .prompt? // tostring) | tostring | gsub("\n"; " ") | .[0:110])"
      elif .type == "text" then "  \(.text | gsub("\n"; " ") | .[0:160])" else empty end
    elif .type == "result" then "result: \(.subtype // "?"), \(.num_turns // "?") turns, $\(.total_cost_usd // "?")\n\(.result // "")"
    else empty end) catch empty'
}

# Workspace trust, as a person would accept it; otherwise Claude Code ignores the project's permissions.
prep() {
  [ -d "$repo/.git" ] || die "no clone in the volume"
  mkdir -p "$HOME" "$repo/.verify-logs/sandbox"
  local f="$HOME/.claude.json"
  [ -s "$f" ] || echo '{}' >"$f"
  jq --arg p "$repo" '.projects[$p].hasTrustDialogAccepted = true' "$f" >"$f.tmp" && mv "$f.tmp" "$f"
}

sync() {
  local host mine
  mkdir -p "$work/home"
  b="$(mktemp)" # not local: the EXIT trap runs after this function returned
  trap 'rm -f "$b"' EXIT
  cat >"$b"
  if [ ! -d "$repo/.git" ]; then
    rm -rf "$repo"
    git clone -q -b main "$b" "$repo"
    git -C "$repo" remote remove origin
    echo "sandbox: cloned host main $(git -C "$repo" rev-parse --short main)"
    return
  fi
  git -C "$repo" fetch -q "$b" +refs/heads/main:refs/sandbox-host/main
  host="$(git -C "$repo" rev-parse refs/sandbox-host/main)"
  git -C "$repo" update-ref -d refs/sandbox-host/main
  mine="$(git -C "$repo" rev-parse main)"
  if [ "$host" = "$mine" ]; then
    echo "sandbox: main is host main"
  elif git -C "$repo" merge-base --is-ancestor "$mine" "$host"; then
    [ "$(git -C "$repo" branch --show-current)" = main ] || die "the clone in the volume is not on main: run.sh --remove --force"
    git -C "$repo" merge -q --ff-only "$host" || die "cannot fast-forward sandbox main (uncommitted changes in the clone?): --shell to look, or run.sh --remove --force"
    echo "sandbox: fast-forwarded main to host main ${host:0:7}"
  elif git -C "$repo" merge-base --is-ancestor "$host" "$mine"; then
    echo "sandbox: main is ahead of host main; kept (fetch.sh brings it back)"
  else
    die "sandbox main and host main have diverged. Keep the sandbox work: fetch.sh, merge it on the host, then run.sh --remove --force. Drop it: run.sh --remove --force"
  fi
}

case "${1:-}" in
  sync) sync ;;
  status)
    [ -d "$repo/.git" ] || exit 0
    echo "main $(git -C "$repo" rev-parse main)"
    git -C "$repo" for-each-ref --format='branch %(refname:short)' refs/heads | grep -vx 'branch main' || true
    git -C "$repo" worktree list --porcelain | awk '/^worktree /{n++; if (n > 1) print "worktree " substr($0, 10)}'
    ;;
  bundle) git -C "$repo" bundle create - main ;;
  progress) progress ;;
  run)
    prep
    cd "$repo"
    log="$repo/.verify-logs/sandbox/run-$(date +%Y%m%d-%H%M%S).jsonl"
    err="${log%.jsonl}.stderr.log"
    limit="${SANDBOX_TIMEOUT:-24h}"
    set +e
    # Ceiling 0: by default claude -p waits 10 idle minutes for its background agents, then stops them, drops their
    # partial results and exits 0. The time limit is what ends a hung run.
    CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 timeout --kill-after=60s "$limit" \
      claude -p --agent backlog-runner --permission-mode bypassPermissions --output-format stream-json --verbose \
      "${2:-Run the lowest open milestone}" </dev/null 2>"$err" | tee "$log" | progress
    rc="${PIPESTATUS[0]}"
    cat "$err" >&2
    case "$rc" in
      124) echo "stopped at the time limit $limit (SANDBOX_TIMEOUT)" >&2 ;;
      137) echo "killed: out of memory, or it ignored the time limit $limit (SANDBOX_TIMEOUT)" >&2 ;;
    esac
    if grep -q '^Background tasks still running' "$err"; then
      echo "background agents were stopped before they finished: the result is incomplete" >&2
      [ "$rc" != 0 ] || rc=1
    fi
    echo "full log (in the volume): $log"
    exit "$rc"
    ;;
  check) prep; cd "$repo"; exec bash tools/verify.sh all ;;
  shell) prep; cd "$repo"; exec bash ;;
  *) echo "usage: sandbox-entry sync|status|bundle|run PROMPT|check|shell|progress" >&2; exit 2 ;;
esac
