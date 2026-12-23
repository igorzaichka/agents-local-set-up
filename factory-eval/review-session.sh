#!/usr/bin/env bash
# Second container of a reviewer eval run: only /work (repo + prompt) and /out are mounted, no answer keys.
# A minimal dispatcher starts `review` through the Agent tool, as the orchestrator does, so the stage gets its own
# frontmatter (model, effort, preloaded skills, turn cap). review_grade.py rejects a run whose prompt was changed.
# usage: review-session.sh <slug>
set -euo pipefail
wt="/work/slugkit/.claude/worktrees/$1"
cp /work/prompt.txt /out/prompt.txt
cd "$wt"
# Trust the throwaway workspace, as a person would in the trust dialog.
python3 - "$wt" <<'PY'
import json, os, sys
from pathlib import Path
p = Path(os.environ["HOME"]) / ".claude.json"
d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
for path in ("/work/slugkit", sys.argv[1]):
    d.setdefault("projects", {}).setdefault(path, {})["hasTrustDialogAccepted"] = True
p.write_text(json.dumps(d), encoding="utf-8")
PY
# Wait ceiling 0: by default claude -p stops a background agent after 10 idle minutes and still exits 0.
CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 timeout 30m claude -p "Call the Agent tool exactly once: subagent_type \"review\", no model, effort or isolation parameter, and as prompt the text between the two marker lines, copied character for character without the markers. Do not review, read or run anything yourself. When the agent has finished, answer: done

=====PROMPT=====
$(cat /work/prompt.txt)
=====PROMPT=====" \
    --model sonnet --effort low --output-format stream-json --verbose --permission-mode bypassPermissions \
    >/out/run.jsonl 2>/out/claude-stderr.log
