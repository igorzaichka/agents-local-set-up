"""Per-stage token/turn/cache metrics for dark-factory runs, from Claude Code transcripts.

Reads ~/.claude/projects/<this repo + its worktrees>/<session>/subagents/agent-*.jsonl
(+ .meta.json for the stage name). Stdlib only, read-only.

Usage:
    python tools/factory-metrics.py                 # all runs, table per stage
    python tools/factory-metrics.py --since 2026-10-01
    python tools/factory-metrics.py --json > .verify-logs/metrics-<date>.json   # eval baseline
    python tools/factory-metrics.py --reviews       # + review cycles / first-pass approval / tokens per task
    python tools/factory-metrics.py --repo <path>   # another factory repo

Columns per stage: runs, turns (avg/max), peak context tokens (avg/max), output tokens,
cache hit % (read / (read + write + uncached)), 1h share of cache writes, wall minutes (avg/max).
--reviews reads the append-only `.speckit/<slug>/review.md` logs (tools/factory/persist_review.py
format): review cycles per task and per slice, first-pass approval rate (slice / task), and pipeline
tokens (input incl. cache + output, stages only) per orchestrator run. review.md files without
`## S<k> cycle <n> -- Verdict:` entries are counted as `legacy` (no cycle history).
Use: compare two --json snapshots before/after one harness change (factory docs: Evals).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

STAGES = ("orchestrator", "intake", "dev", "qa", "review")
ROOT = Path(__file__).resolve().parent.parent
ENTRY_RE = re.compile(r"^## (S[1-9]\d?) cycle (\d+) -- Verdict: (approved|changes-requested)[ \t]*$", re.M)


def project_dirs(root: Path = ROOT) -> list[str]:
    key = re.sub(r"[^A-Za-z0-9]", "-", str(root))
    base = Path.home() / ".claude" / "projects"
    return sorted(glob.glob(str(base / (key + "*"))))


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def agent_run(path: str) -> dict | None:
    meta_path = path[: -len(".jsonl")] + ".meta.json"
    try:
        meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    stage = meta.get("agentType", "?")
    seen: set[str] = set()
    turns = out = read = write = uncached = w1h = peak = 0
    first = last = None
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        t = o.get("timestamp")
        if t:
            first = first or t
            last = t
        if o.get("type") != "assistant":
            continue
        rid = o.get("requestId") or o.get("uuid")
        if rid in seen:  # one API request can span several transcript lines
            continue
        seen.add(rid)
        u = (o.get("message") or {}).get("usage") or {}
        cr, cw, inp = (
            u.get("cache_read_input_tokens", 0),
            u.get("cache_creation_input_tokens", 0),
            u.get("input_tokens", 0),
        )
        turns += 1
        out += u.get("output_tokens", 0)
        read += cr
        write += cw
        uncached += inp
        w1h += (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)
        peak = max(peak, cr + cw + inp)
    if not turns:
        return None
    minutes = (ts(last) - ts(first)).total_seconds() / 60 if first and last else 0.0
    return {
        "stage": stage,
        "start": first,
        "turns": turns,
        "peak_ctx": peak,
        "output": out,
        "cache_read": read,
        "cache_write": write,
        "uncached": uncached,
        "write_1h": w1h,
        "minutes": minutes,
    }


def collect(since: str | None, root: Path = ROOT) -> list[dict]:
    runs = []
    for d in project_dirs(root):
        for f in glob.glob(os.path.join(d, "*", "subagents", "agent-*.jsonl")):
            r = agent_run(f)
            if r and (not since or (r["start"] or "") >= since):
                runs.append(r)
    return runs


def summarize(runs: list[dict]) -> dict[str, dict]:
    res = {}
    for stage in sorted(
        {r["stage"] for r in runs}, key=lambda s: (s not in STAGES, STAGES.index(s) if s in STAGES else 0, s)
    ):
        rs = [r for r in runs if r["stage"] == stage]
        tot_in = sum(r["cache_read"] + r["cache_write"] + r["uncached"] for r in rs) or 1
        tot_w = sum(r["cache_write"] for r in rs) or 1
        res[stage] = {
            "runs": len(rs),
            "turns_avg": round(statistics.mean(r["turns"] for r in rs), 1),
            "turns_max": max(r["turns"] for r in rs),
            "peak_ctx_avg": round(statistics.mean(r["peak_ctx"] for r in rs)),
            "peak_ctx_max": max(r["peak_ctx"] for r in rs),
            "input_tokens": sum(r["cache_read"] + r["cache_write"] + r["uncached"] for r in rs),
            "output_tokens": sum(r["output"] for r in rs),
            "cache_hit_pct": round(100 * sum(r["cache_read"] for r in rs) / tot_in, 1),
            "write_1h_pct": round(100 * sum(r["write_1h"] for r in rs) / tot_w, 1),
            "minutes_avg": round(statistics.mean(r["minutes"] for r in rs), 1),
            "minutes_max": round(max(r["minutes"] for r in rs), 1),
        }
    return res


def review_stats(root: Path) -> dict:
    """Review cycles and first-pass approval from append-only .speckit/*/review.md logs."""
    tasks, legacy = [], 0
    for f in sorted((root / ".speckit").glob("*/review.md")):
        entries = ENTRY_RE.findall(f.read_text(encoding="utf-8", errors="replace"))
        if not entries:
            legacy += 1
            continue
        slices: dict[str, list[tuple[int, str]]] = {}
        for sl, cycle, verdict in entries:
            slices.setdefault(sl, []).append((int(cycle), verdict))
        first = sum(1 for es in slices.values() if (1, "approved") in es)
        tasks.append(
            {
                "task": f.parent.name,
                "slices": len(slices),
                "cycles": len(entries),
                "first_pass_slices": first,
                "approved": all(sorted(es)[-1][1] == "approved" for es in slices.values()),
            }
        )
    n_sl = sum(t["slices"] for t in tasks)
    return {
        "tasks": len(tasks),
        "legacy": legacy,
        "slices": n_sl,
        "approved_tasks": sum(t["approved"] for t in tasks),
        "cycles_per_task": round(statistics.mean(t["cycles"] for t in tasks), 2) if tasks else 0,
        "cycles_per_slice": round(sum(t["cycles"] for t in tasks) / n_sl, 2) if n_sl else 0,
        "first_pass_slice_pct": round(100 * sum(t["first_pass_slices"] for t in tasks) / n_sl, 1) if n_sl else 0,
        "first_pass_task_pct": (
            round(100 * sum(t["first_pass_slices"] == t["slices"] for t in tasks) / len(tasks), 1) if tasks else 0
        ),
    }


def per_task(res: dict[str, dict]) -> dict:
    """Pipeline-stage tokens per orchestrator run (= one task): all input incl. cache, and output."""
    runs = (res.get("orchestrator") or {}).get("runs", 0)
    stages = [s for st, s in res.items() if st in STAGES]
    tokens = sum(s["input_tokens"] + s["output_tokens"] for s in stages)
    out = sum(s["output_tokens"] for s in stages)
    return {
        "orchestrator_runs": runs,
        "tokens_per_task": round(tokens / runs) if runs else 0,
        "output_tokens_per_task": round(out / runs) if runs else 0,
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", help="ISO date, e.g. 2026-10-01")
    ap.add_argument("--json", action="store_true", help="machine-readable summary")
    ap.add_argument("--reviews", action="store_true", help="add review-cycle and per-task summary")
    ap.add_argument("--repo", type=Path, default=ROOT, help="factory repo root (default: this repo)")
    a = ap.parse_args(argv)
    root = a.repo.resolve()
    res = summarize(collect(a.since, root))
    rev = review_stats(root) | per_task(res) if a.reviews else None
    if a.json:
        out = {"since": a.since, "stages": res}
        if rev is not None:
            out["reviews"] = rev
        print(json.dumps(out, indent=2))
        return 0
    if rev is not None:
        print("reviews: " + "  ".join(f"{k}={v}" for k, v in rev.items()))
    if not res:
        print("no subagent transcripts found")
        return 0
    cols = [
        "runs",
        "turns_avg",
        "turns_max",
        "peak_ctx_avg",
        "peak_ctx_max",
        "input_tokens",
        "output_tokens",
        "cache_hit_pct",
        "write_1h_pct",
        "minutes_avg",
        "minutes_max",
    ]
    print("stage".ljust(14) + "".join(c.rjust(14) for c in cols))
    for stage, s in res.items():
        print(stage.ljust(14) + "".join(str(s[c]).rjust(14) for c in cols))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
