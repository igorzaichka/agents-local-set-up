"""Render a `claude -p --output-format stream-json --verbose` event stream as a compact stage log.

Usage: claude -p ... --output-format stream-json --verbose | tee run.jsonl | python3 factory-eval/render.py

Shows what a viewer needs to follow the pipeline and nothing else: stage starts and ends (stages run
as background subagents; the end comes from the `task_notification` event), files a stage writes
(Write/Edit or `cat > file <<EOF`), verify/backlog/merge commands with their PASS/FAIL lines, review
verdicts as the orchestrator persists them, and one final summary. Every line carries the real elapsed
time, so a sped-up recording still shows the true duration. Unknown events are skipped.
"""

from __future__ import annotations

import json
import re
import sys
import time

T0 = time.monotonic()
C = {"dim": "\033[2m", "b": "\033[1m", "g": "\033[32m", "r": "\033[31m"}
C |= {"y": "\033[33m", "c": "\033[36m", "m": "\033[35m"}
RST = "\033[0m"
STAGE_COLOR = {"intake": "c", "dev": "y", "qa": "m", "review": "g", "orchestrator": "b"}
# Commands worth showing, cut to the command itself (no cd prefix, heredoc body or pipes).
SHOW_CMDS = (
    re.compile(r"tools/verify\.sh(?:[ \t]+(?!\d*>)[^\s;&|<>]+)*"),
    re.compile(r"backlog task (?:edit|create)(?:[ \t]+(?!\d*>)(?:\"[^\"]*\"|[^\s;&|<>]+))*"),
    re.compile(r"tools/(?:merge-worktree|runner_merge)\.sh(?:[ \t]+(?!\d*>)[^\s;&|<>]+)*"),
)
HEREDOC_WRITE = re.compile(r"cat\s+>{1,2}\s*([^\s<;&|]+)\s*<<")
HEREDOC_BODY = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n\s*\2[ \t]*(?=\n|$)", re.S)
PERSIST_REVIEW = re.compile(r"persist_review\.py add (\S+) (S\d+) (\d+)")
VERDICT = re.compile(r"Verdict:\s*\**\s*(approved|changes-requested)", re.I)
RESULT_LINE = re.compile(r"^\s*(PASS|FAIL|SKIP)\b|^Ran \d+ tests?|^(OK|FAILED)( \(|$)")
TEST_FAIL_LINE = re.compile(r"\.\.\. (FAIL|ERROR)$|^FAILED \S+::")  # unittest / pytest case lines
WIDTH = 104

stages: dict[str, str] = {}  # Agent tool_use id -> stage name
started: dict[str, float] = {}
cmds: set[str] = set()  # Bash tool_use ids whose PASS/FAIL lines are shown
state = {"init": False, "turns": 0, "cost": None, "result": ""}


def out(stage: str, text: str, color: str = "") -> None:
    m, s = divmod(int(time.monotonic() - T0), 60)
    tag = f"{C.get(STAGE_COLOR.get(stage, 'dim'), '')}{stage:<12}{RST}"
    line = text if len(text) <= WIDTH - 20 else text[: WIDTH - 21] + "…"
    print(f"{C['dim']}{m:02d}:{s:02d}{RST} {tag} {C.get(color, '')}{line}{RST}", flush=True)


def short_path(p: str) -> str:
    p = re.sub(r"^.*?/\.claude/worktrees/[^/]+/", "", p)
    return re.sub(r"^/work/[^/]+/", "", p)


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def on_bash(stage: str, tid: str, cmd: str) -> None:
    for path in HEREDOC_WRITE.findall(cmd):
        out(stage, f"✎ {short_path(path)}")
    review = PERSIST_REVIEW.search(cmd)
    if review:
        verdict = VERDICT.search(cmd)
        v = verdict.group(1).lower() if verdict else "?"
        out("review", f"verdict {review.group(2)} cycle {review.group(3)}: {v}", "g" if v == "approved" else "r")
    code = HEREDOC_BODY.sub("<<…", cmd)  # commands only; a heredoc body is data (e.g. a review report)
    shown = [m.group(0).strip() for rx in SHOW_CMDS for m in rx.finditer(code)]
    for c in dict.fromkeys(shown):  # unique, in order
        out(stage, f"$ {c}", "dim")
    if any("verify.sh" in c for c in shown):
        cmds.add(tid)


def on_tool_use(stage: str, block: dict) -> None:
    name, inp, tid = block.get("name"), block.get("input") or {}, block.get("id", "")
    if name in ("Agent", "Task"):
        sub = inp.get("subagent_type", "agent")
        stages[tid], started[tid] = sub, time.monotonic()
        out(sub, f"▶ {inp.get('description', '')}", "b")
    elif name in ("Write", "Edit", "MultiEdit"):
        out(stage, f"✎ {short_path(inp.get('file_path', ''))}")
    elif name == "Bash":
        on_bash(stage, tid, inp.get("command", ""))


def on_stage_end(tid: str, status: str) -> None:
    mins = (time.monotonic() - started[tid]) / 60
    out(stages[tid], f"✓ {status} in {mins:.1f} min", "g" if status == "completed" else "r")


def on_tool_result(stage: str, block: dict) -> None:
    tid = block.get("tool_use_id", "")
    if tid in stages and not text_of(block.get("content")).startswith(
        "Async agent launched"
    ):  # foreground stage finished
        on_stage_end(tid, "failed" if block.get("is_error") else "completed")
    if tid in cmds:
        lines = text_of(block.get("content")).splitlines()
        shown = [ln for ln in lines if RESULT_LINE.search(ln)]
        failing = [ln for ln in lines if TEST_FAIL_LINE.search(ln)]
        if failing and not any(ln.lstrip().startswith("FAIL test") for ln in shown):
            # Output piped through tail/head can drop the step line; the test runner lines still show red.
            first = next((ln.strip() for ln in lines if "Error:" in ln), "")
            out(stage, f"  red: {len(failing)} failing test case(s) {first}".rstrip(), "r")
        for ln in shown:
            out(stage, "  " + ln.strip(), "r" if re.search(r"FAIL", ln) else "g")


def on_system(ev: dict) -> None:
    sub = ev.get("subtype")
    if sub == "init" and not state["init"]:
        state["init"] = True
        out("orchestrator", f"session start · model {ev.get('model', '?')}", "dim")
    elif sub == "task_notification":  # background stage finished
        tid = ev.get("tool_use_id", "")
        if tid in stages:
            on_stage_end(tid, ev.get("status", "done"))


def summary() -> None:
    m, s = divmod(int(time.monotonic() - T0), 60)
    cost = state["cost"]
    tail = f" · ${cost:.2f} API-equivalent" if cost is not None else ""
    out("orchestrator", f"■ done · {m}:{s:02d} wall · {state['turns']} orchestrator turns{tail}", "b")
    for ln in state["result"].strip().splitlines()[:8]:
        out("orchestrator", "  " + ln)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for raw in sys.stdin:
        try:
            ev = json.loads(raw)
        except ValueError:
            continue
        parent = ev.get("parent_tool_use_id")
        stage = stages.get(parent, "orchestrator") if parent else "orchestrator"
        kind = ev.get("type")
        if kind == "system":
            on_system(ev)
        elif kind in ("assistant", "user"):
            for block in (ev.get("message") or {}).get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    on_tool_use(stage, block)
                elif block.get("type") == "tool_result":
                    on_tool_result(stage, block)
        elif kind == "result":  # one per main-thread turn; keep the last
            state["turns"] += ev.get("num_turns") or 0
            state["cost"] = ev.get("total_cost_usd", state["cost"])
            state["result"] = ev.get("result") or state["result"]
    summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
