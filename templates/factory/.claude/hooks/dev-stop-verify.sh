#!/usr/bin/env bash
# SubagentStop hook, matcher `dev`, in .claude/settings.json: deterministic checks when a dev run wants to stop.
# 1. "claims tests pass": `tools/verify.sh test-touched` in the agent's cwd (the worktree).
# 2. test-first: tools/factory/red_evidence.py finds a red test run in this dev run's transcript
#    (or a `Red: n/a -- <reason>` line in the last message).
# Either fails -> {"decision":"block","reason":...} on stdout, exit 0, so dev keeps working once. Not exit 2: Claude Code
# reads that as a missing hook script, and lets dev stop, when stderr holds "No such file" or "can't open" as test output may.
# Second stop (stop_hook_active) or any internal problem -> allow. On main / no verify runner -> allow.

payload="$(cat)"
# Interpreter: project venv first (Windows/POSIX layouts), then PATH. Absolute: the cwd changes below.
root="$(cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null && pwd)"
py=python; for p in "$root/.venv/Scripts/python.exe" "$root/.venv/bin/python"; do [ -x "$p" ] && py="$p"; done
read -r active cwd < <(printf '%s' "$payload" | "$py" -I -c 'import json,sys
d=json.load(sys.stdin.buffer); sys.stdout.buffer.write(" ".join((str(d.get("stop_hook_active",False)).lower(), d.get("cwd",""))).encode())' 2>/dev/null)
# Bytes, not print: on Windows that adds a \r to cwd and `cd` fails (exit 1 = gate silently off).

[ "${active:-true}" = "true" ] && exit 0
[ -n "${cwd:-}" ] && { cd "$cwd" 2>/dev/null || exit 1; }
[ -f tools/verify.sh ] || exit 0
[ "$(git rev-parse --abbrev-ref HEAD 2>/dev/null)" = "main" ] && exit 0

# Block with the reason on stdin.
block() {
    local reason json
    reason="$(cat)"
    json="$(printf '%s' "$reason" | "$py" -I -c 'import json,sys
r=sys.stdin.buffer.read().decode("utf-8","replace").replace("\r\n","\n"); print(json.dumps({"decision":"block","reason":r}))' 2>/dev/null)"
    [ -n "$json" ] && { printf '%s\n' "$json"; exit 0; }
    echo "blocked, see stderr" # stdout must not be blank (header)
    printf '%s\n' "$reason" >&2
    exit 2
}

# Lock wait well under this hook's 600 s timeout: the suite itself may still have to run after it.
if ! out="$(VERIFY_LOCK_WAIT="${VERIFY_LOCK_WAIT:-240}" bash tools/verify.sh test-touched 2>&1)"; then
    if grep -q '^BUSY ' <<<"$out" && ! grep -qE '^(FAIL|ERROR) ' <<<"$out"; then
        block <<<"[dev-stop-verify] the tests are still running in another verify.sh of this worktree. Run tools/verify.sh test-touched again (it waits, then reuses that result) and finish on its verdict."
    fi
    block <<<"[dev-stop-verify] tools/verify.sh test-touched FAILED -- fix, or report [E001]/[E002] with these lines:
$(head -n 30 <<<"$out")"
fi

[ -f tools/factory/red_evidence.py ] || exit 0
printf '%s' "$payload" | "$py" tools/factory/red_evidence.py >/dev/null 2>&1
[ $? -eq 1 ] || exit 0 # 0 = red seen / exempt, 2 = bad input -> allow
block <<'EOF'
[dev-stop-verify] no red test run in this dev run: the tests were never seen failing, so nothing proves
they reach the behaviour. Prove it now. Set the new/changed source (not the tests) aside in a patch file:
  $ git add -N -- <source files> && git diff --binary --no-ext-diff --no-color HEAD -- <source files> > .verify-logs/red.patch
  $ git apply -R .verify-logs/red.patch
  $ tools/verify.sh test-touched
  $ git apply .verify-logs/red.patch
The third command must FAIL on the behaviour tests; after the fourth re-run it green. Never use the git stash: all
worktrees share it, and a parallel run can pop your source. Quote the FAIL line as `Red: <line>` in your report.
Nothing to prove (style-only fix cycle, docs/config only) -> end your report with `Red: n/a -- <reason>`.
EOF
