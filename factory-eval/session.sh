#!/usr/bin/env bash
# One eval run: the task through the pipeline, then the branch state. Runs in the eval container
# (inside asciinema when recording).
set -u
cd /work/slugkit || exit 1
say() { printf '\n\033[1;36m%s\033[0m\n' "$*"; sleep 2; }

say "# One Backlog task → dark-factory pipeline (intake → dev → qa → review) → merge-ready branch"
backlog task list --plain
id="$(backlog task list --plain | grep -oE 'DEMO-[0-9]+' | head -n 1)"
slug="$(printf '%s' "$id" | tr '[:upper:]' '[:lower:]')-${EVAL_TASK:-slugify}"
# Same as backlog-runner's Agent(isolation: "worktree"): the harness creates the worktree from local
# main and starts the orchestrator inside it; Step 0 then sees "already isolated".
wt=".claude/worktrees/$slug"
git worktree add -q "$wt" -b "$slug" main
cd "$wt" || exit 1
say "\$ claude -p --agent orchestrator \"Run $id\"    # in worktree $wt; real run, idle time compressed"
# Trust the throwaway workspace, as a person would in the trust dialog; otherwise Claude Code ignores
# the project's permissions.allow entries (and says so on stderr).
python3 - "$PWD" <<'PY'
import json, os, sys
from pathlib import Path
p = Path(os.environ["HOME"]) / ".claude.json"
d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
for path in ("/work/slugkit", sys.argv[1]):
    d.setdefault("projects", {}).setdefault(path, {})["hasTrustDialogAccepted"] = True
p.write_text(json.dumps(d), encoding="utf-8")
PY
# stderr (progress notes such as "Waiting for background work") goes to a log, not the recording.
# Wait ceiling 0: by default claude -p stops its background stages after 10 idle minutes and still exits 0.
t0=$(date +%s)
CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 timeout 2h claude -p --agent orchestrator "Run $id" \
    --output-format stream-json --verbose --include-hook-events --permission-mode bypassPermissions 2>/out/claude-stderr.log \
    | tee /out/run.jsonl | python3 /src/factory-eval/render.py
echo $(($(date +%s) - t0)) >/out/claude-wall-seconds

say "# Behaviours intake specified (test first, one test per behaviour)"
grep -hE '^\s*[-|*]*\s*\**B[0-9]+' .speckit/*/spec.md | head -n 8 | cut -c1-100
say "# Change on the branch (not merged: a person does that)"
git add -A >/dev/null 2>&1
git diff --cached --stat main | tail -n 8
say "\$ tools/verify.sh all"
if tools/verify.sh all; then
    say "# Merge-ready. Person reviews, then: /merge-worktree $(basename "$wt")"
else
    say "# NOT merge-ready: verify is red (see above)"
fi
sleep 3
