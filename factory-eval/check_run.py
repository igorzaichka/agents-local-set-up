"""Grade one factory eval run: pass/fail checks + measures -> result.json.

Usage (in the eval container, after the session):
    python3 check_run.py --stream run.jsonl --main /work/slugkit --worktree <wt> \
        [--metrics metrics.json] [--wall-seconds N] [--task DEMO-001] [--rev <git rev>] > result.json

Checks (all must pass):
  run_completed    last `result` event is a success, not an error
  no_error_codes   no `[E00x]` stop in the final answers
  in_worktree      the session ran inside `.claude/worktrees/`
  main_untouched   main checkout has no changes (the pipeline never merges)
  stages_ran       intake, dev and review each started and completed (qa optional: skipped for small)
  test_first       every dev run saw a red test step, or review got `Red: n/a -- <reason>` for it, or it is a fix cycle
                   that reports `Red: n/a -- <reason>` on a slice whose earlier dev run was red
  dev_gate_ran     the SubagentStop hook ran for every dev run (only when the stream carries hook events)
  review_approved  `.speckit/*/review.md`: every slice's latest entry is approved
  verify_green     `tools/verify.sh all` passes in the worktree
  slices_expected  at least the task's `expect.min_slices` reviewed slices (task.json)
  qa_when_required qa ran when intake rated the task medium or large (plan.md `Complexity`),
                   or when the task sets `expect.qa`
Measures: wall/cost/turns, stage runs, slices, review cycles, first pass, pipeline tokens.
Also recorded: `claude_version` and `models` per stage, as the messages name them (an alias says nothing).
Exit 0 all checks pass, 1 any check failed, 2 bad input.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

RED_RE = re.compile(r"^\s*FAIL (test[\w-]*)\b(?!.*timed out after)", re.M)  # same rule as tools/factory/red_evidence.py
ASYNC_LAUNCH = "Async agent launched"
RED_NA_RE = re.compile(r"^\s*\**Red:\**\s*n/a\s*--\s*\S.{2,}$", re.M | re.I)
RED_MISSING_RE = re.compile(r"^\s*\**Red:\**\s*missing\b", re.M | re.I)
SLICE_RE = re.compile(r"\bSlice:\W*(S[1-9]\d?)\b")
ERROR_CODE_RE = re.compile(r"\[E00\d\]")
ENTRY_RE = re.compile(r"^## (S[1-9]\d?) cycle (\d+) -- Verdict: (approved|changes-requested)[ \t]*$", re.M)
REQUIRED_STAGES = ("intake", "dev", "review")
COMPLEXITY = ("small", "medium", "large")  # orchestrator: qa is skipped only for small
COMPLEXITY_RE = re.compile(r"Complexity\W{0,4}\s*(small|medium|large)\b", re.I)
PIPELINE_STAGES = ("orchestrator", "intake", "dev", "qa", "review")
VERIFY_TIMEOUT_S = 900


def load_events(path: Path) -> list[dict]:
    events = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict):
            events.append(ev)
    return events


def blocks(ev: dict) -> list[dict]:
    content = (ev.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def result_text(block: dict) -> str:
    c = block.get("content")
    if isinstance(c, list):
        return "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
    return c if isinstance(c, str) else ""


def exempt_dev_runs(launches: list[tuple[str, str, str]], reports: dict[str, str], red: set[str]) -> int:
    """Dev runs without a red step that need none: review was told `n/a`, or a fix cycle builds on the slice's red."""
    exempt = 0
    red_slices: set[str] = set()
    for k, (tid, stage, prompt) in enumerate(launches):
        if stage != "dev":
            continue
        slice_id = m.group(1) if (m := SLICE_RE.search(prompt)) else ""
        if tid in red:
            red_slices.add(slice_id)
            continue
        review = next((p for _, s, p in launches[k + 1 :] if s == "review"), "")
        fix_cycle = slice_id in red_slices and bool(RED_NA_RE.search(reports.get(tid, "")))
        exempt += bool(RED_NA_RE.search(review)) or (fix_cycle and not RED_MISSING_RE.search(review))
    return exempt


def stream_facts(events: list[dict]) -> dict:
    """Everything the checks need from the event stream (pure; unit-tested)."""
    agents: dict[str, str] = {}  # Agent tool_use id -> subagent_type
    launches: list[tuple[str, str, str]] = []  # (Agent tool_use id, subagent_type, prompt) in launch order
    reports: dict[str, str] = {}  # Agent tool_use id -> its last text
    completed: Counter[str] = Counter()
    red_by_agent: set[str] = set()
    results = [e for e in events if e.get("type") == "result"]
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    for ev in events:
        notified = ev.get("type") == "system" and ev.get("subtype") == "task_notification"
        if notified and ev.get("status") == "completed" and ev.get("tool_use_id") in agents:
            completed[agents[ev["tool_use_id"]]] += 1
        for b in blocks(ev):
            if b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task"):
                inp = b.get("input") or {}
                agents[b.get("id", "")] = inp.get("subagent_type", "?")
                launches.append((b.get("id", ""), inp.get("subagent_type", "?"), inp.get("prompt", "")))
            elif b.get("type") == "text" and ev.get("type") == "assistant" and ev.get("parent_tool_use_id"):
                reports[ev["parent_tool_use_id"]] = b.get("text", "")
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in agents:
                # A foreground stage ends with its report as the tool result, and sends neither a notification nor its
                # text; a background one gets "Async agent launched ..." here and a notification later.
                if not b.get("is_error") and not result_text(b).startswith(ASYNC_LAUNCH):
                    completed[agents[b["tool_use_id"]]] += 1
                    reports[b["tool_use_id"]] = result_text(b)
            elif b.get("type") == "tool_result" and ev.get("parent_tool_use_id") and RED_RE.search(result_text(b)):
                red_by_agent.add(ev["parent_tool_use_id"])
    started = Counter(agents.values())
    dev_ids = [i for i, t in agents.items() if t == "dev"]
    reds = sum(i in red_by_agent for i in dev_ids)
    exempt = exempt_dev_runs(launches, reports, red_by_agent)
    last = results[-1] if results else {}
    hooks = [e for e in events if e.get("type") == "system" and e.get("subtype") == "hook_response"]
    gate = [e for e in hooks if e.get("hook_event") == "SubagentStop"]  # the template wires it for dev only
    return {
        "cwd": init.get("cwd", ""),
        "started": dict(started),
        "completed": dict(completed),
        "dev_runs": len(dev_ids),
        "dev_runs_red": reds,
        "dev_runs_exempt": exempt,
        "dev_gate_runs": len(gate) if hooks else None,
        "dev_gate_blocks": sum('"decision": "block"' in (e.get("stdout") or "") for e in gate) if hooks else None,
        "success": bool(results) and last.get("subtype") == "success" and not last.get("is_error"),
        "error_codes": sorted({m for r in results for m in ERROR_CODE_RE.findall(r.get("result") or "")}),
        "cost_usd": last.get("total_cost_usd"),
        "orchestrator_turns": sum(r.get("num_turns") or 0 for r in results),
    }


def claude_version(events: list[dict]) -> str | None:
    return next((e["claude_code_version"] for e in events if e.get("claude_code_version")), None)


def models_used(events: list[dict], main: str = "orchestrator") -> dict[str, list[str]]:
    """{stage: model IDs its messages came from}; `other` = billed in the result, but in no message of the stream."""
    stage_of = {
        b.get("id"): (b.get("input") or {}).get("subagent_type", "?")
        for ev in events
        for b in blocks(ev)
        if b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task")
    }
    used: dict[str, set[str]] = {}
    for ev in events:
        model = (ev.get("message") or {}).get("model") if ev.get("type") == "assistant" else None
        if model and not model.startswith("<"):  # <synthetic>: written by the harness
            parent = ev.get("parent_tool_use_id")
            used.setdefault(stage_of.get(parent, "?") if parent else main, set()).add(model)
    results = [e.get("modelUsage") or {} for e in events if e.get("type") == "result"]
    billed = {(use or {}).get("canonicalModel") or model for r in results for model, use in r.items()}
    if other := billed - set().union(*used.values()):
        used["other"] = other
    return {stage: sorted(models) for stage, models in used.items()}


def review_facts(worktree: Path | None) -> dict:
    slices: dict[str, list[tuple[int, str]]] = {}
    plans = sorted(worktree.glob(".speckit/*/plan.md")) if worktree else []
    for f in sorted(worktree.glob(".speckit/*/review.md")) if worktree else []:
        for sl, cyc, verdict in ENTRY_RE.findall(f.read_text(encoding="utf-8", errors="replace")):
            slices.setdefault(f"{f.parent.name}/{sl}", []).append((int(cyc), verdict))
    return {
        "slices": len(slices),
        "review_cycles": sum(len(v) for v in slices.values()),
        "approved": bool(slices) and all(sorted(v)[-1][1] == "approved" for v in slices.values()),
        "first_pass": bool(slices) and all((1, "approved") in v for v in slices.values()),
        "complexity": max(
            (COMPLEXITY.index(m) for f in plans for m in COMPLEXITY_RE.findall(f.read_text("utf-8", "replace"))),
            default=-1,
        ),
    }


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def pipeline_tokens(metrics: Path | None) -> int | None:
    if not metrics or not metrics.is_file():
        return None
    try:
        stages = json.loads(metrics.read_text(encoding="utf-8")).get("stages", {})
    except ValueError:
        return None
    return sum(s.get("input_tokens", 0) + s.get("output_tokens", 0) for k, s in stages.items() if k in PIPELINE_STAGES)


def grade(facts: dict, review: dict, main_dirty: bool, verify_ok: bool, expect: dict | None = None) -> dict[str, bool]:
    expect = expect or {}
    qa_ran = facts["started"].get("qa", 0) >= 1 and facts["completed"].get("qa", 0) >= facts["started"].get("qa", 0)
    gate = {} if facts["dev_gate_runs"] is None else {"dev_gate_ran": facts["dev_gate_runs"] >= facts["dev_runs"] > 0}
    return gate | {
        "run_completed": facts["success"],
        "no_error_codes": not facts["error_codes"],
        "in_worktree": "/.claude/worktrees/" in facts["cwd"].replace("\\", "/"),
        "main_untouched": not main_dirty,
        "stages_ran": all(
            facts["started"].get(s, 0) >= 1 and facts["completed"].get(s, 0) >= facts["started"].get(s, 0)
            for s in REQUIRED_STAGES
        ),
        "test_first": facts["dev_runs"] > 0 and facts["dev_runs_red"] + facts["dev_runs_exempt"] >= facts["dev_runs"],
        "review_approved": review["approved"],
        "verify_green": verify_ok,
        "slices_expected": review["slices"] >= expect.get("min_slices", 1),
        "qa_when_required": qa_ran or (review["complexity"] < COMPLEXITY.index("medium") and not expect.get("qa")),
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stream", type=Path, required=True)
    ap.add_argument("--main", type=Path, required=True)
    ap.add_argument("--worktree", type=Path)
    ap.add_argument("--metrics", type=Path)
    ap.add_argument("--wall-seconds", type=float)
    ap.add_argument("--task", default="")
    ap.add_argument("--task-file", type=Path, help="task.json; its `expect` block sets per-task checks")
    ap.add_argument("--rev", default="unknown")
    a = ap.parse_args(argv)
    if not a.stream.is_file() or not a.main.is_dir():
        print("check_run: --stream file and --main dir required", file=sys.stderr)
        return 2
    events = load_events(a.stream)
    facts = stream_facts(events)
    wt = a.worktree if a.worktree and a.worktree.is_dir() else None
    review = review_facts(wt)
    main_dirty = bool(git(a.main, "status", "--porcelain").stdout.strip())
    verify_ok = bool(wt) and (
        subprocess.run(
            ["bash", "tools/verify.sh", "all"], cwd=wt, capture_output=True, timeout=VERIFY_TIMEOUT_S
        ).returncode
        == 0
    )
    expect = json.loads(a.task_file.read_text(encoding="utf-8")).get("expect", {}) if a.task_file else {}
    checks = grade(facts, review, main_dirty, verify_ok, expect)
    result = {
        "task": a.task,
        "rev": a.rev,
        "date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "claude_version": claude_version(events),
        "models": models_used(events),
        "pass": all(checks.values()),
        "checks": checks,
        "measures": {
            "wall_min": round(a.wall_seconds / 60, 1) if a.wall_seconds is not None else None,
            "cost_usd": round(facts["cost_usd"], 2) if facts["cost_usd"] is not None else None,
            "orchestrator_turns": facts["orchestrator_turns"],
            "stage_runs": facts["started"],
            "dev_runs_red": facts["dev_runs_red"],
            "dev_gate_blocks": facts["dev_gate_blocks"],
            "slices": review["slices"],
            "review_cycles": review["review_cycles"],
            "first_pass": review["first_pass"],
            "complexity": COMPLEXITY[review["complexity"]] if review["complexity"] >= 0 else None,
            "pipeline_tokens": pipeline_tokens(a.metrics),
        },
        "error_codes": facts["error_codes"],
    }
    print(json.dumps(result, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
