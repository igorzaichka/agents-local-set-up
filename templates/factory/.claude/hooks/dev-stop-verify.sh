#!/usr/bin/env bash
# Stop hook of the dev agent (frontmatter; runs as SubagentStop): deterministic checks.
# 1. "claims tests pass": `tools/verify.sh test-touched` in the agent's cwd (the worktree).
# 2. test-first: tools/factory/red_evidence.py finds a red test run in this dev run's transcript
#    (or a `Red: n/a -- <reason>` line in the last message).
# Either fails -> exit 2 with the reason on stderr, so dev keeps working once.
# Second stop (stop_hook_active) or any internal problem -> allow. On main / no verify runner -> allow.

payload="$(cat)"
# Interpreter: project venv first (Windows/POSIX layouts), then PATH.
if [ -x .venv/Scripts/python.exe ]; then py=.venv/Scripts/python.exe
elif [ -x .venv/bin/python ]; then py=.venv/bin/python
else py=python; fi
read -r active cwd < <(printf '%s' "$payload" | "$py" -c 'import json,sys
d=json.load(sys.stdin); print(str(d.get("stop_hook_active",False)).lower(), d.get("cwd",""))' 2>/dev/null | tr -d '\r')
# tr: Windows Python prints CRLF; a trailing \r in cwd made `cd` fail (exit 1 = gate silently off).

[ "${active:-true}" = "true" ] && exit 0
[ -n "${cwd:-}" ] && { cd "$cwd" 2>/dev/null || exit 1; }
[ -f tools/verify.sh ] || exit 0
[ "$(git rev-parse --abbrev-ref HEAD 2>/dev/null)" = "main" ] && exit 0

if ! out="$(bash tools/verify.sh test-touched 2>&1)"; then
    {
        echo "[dev-stop-verify] tools/verify.sh test-touched FAILED -- fix, or report [E001]/[E002] with these lines:"
        printf '%s\n' "$out" | head -n 30
    } >&2
    exit 2
fi

[ -f tools/factory/red_evidence.py ] || exit 0
printf '%s' "$payload" | "$py" tools/factory/red_evidence.py >/dev/null 2>&1
[ $? -eq 1 ] || exit 0 # 0 = red seen / exempt, 2 = bad input -> allow
cat >&2 <<'EOF'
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
exit 2
