"""Compare factory eval runs against the committed baseline (or record a new baseline).

Usage:
    python factory-eval/compare.py RESULT.json...                     # report + exit code
    python factory-eval/compare.py --update-baseline RESULT.json...   # write factory-eval/baseline.json

Runs are grouped by task (result.json `task`); each task is compared with its own baseline entry.
Checks: every run must pass every check (a check's pass rate below 100 % fails the eval).
Measures (median over runs, lower is better): a value above baseline x (1 + tolerance) is a regression.
The Claude Code version and the models of the runs are printed next to the baseline's, with a NOTE when the baseline has
no model or another one: its numbers then say as much about the model as about the template.
Runs vary (model sampling), so compare medians of >= 2 runs and keep the tolerance wide.
Exit 0 ok, 1 a check failed, 3 a measure regressed, 2 bad input / no baseline.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

BASELINE = Path(__file__).resolve().parent / "baseline.json"
LOWER_IS_BETTER = ("wall_min", "cost_usd", "orchestrator_turns", "review_cycles", "pipeline_tokens")
DEFAULT_TASK = "slugify"
LEGACY_TASK_IDS = {"DEMO-001": DEFAULT_TASK}  # phase-1 results named the Backlog ID, not the task
TOLERANCE = 0.5  # +50 % over baseline median before a measure counts as regressed
EXIT_OK, EXIT_CHECK, EXIT_INPUT, EXIT_REGRESSION = 0, 1, 2, 3


def load(paths: list[str]) -> list[dict]:
    runs = []
    for p in paths:
        try:
            runs.append(json.loads(Path(p).read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            raise ValueError(f"{p}: {e}") from e
    return runs


def summarize(runs: list[dict]) -> dict:
    names = sorted({c for r in runs for c in r.get("checks", {})})
    checks = {c: sum(bool(r.get("checks", {}).get(c)) for r in runs) / len(runs) for c in names}
    measures = {}
    for m in LOWER_IS_BETTER:
        vals = [r.get("measures", {}).get(m) for r in runs]
        vals = [v for v in vals if isinstance(v, (int, float))]
        measures[m] = round(statistics.median(vals), 3) if vals else None
    first = [r.get("measures", {}).get("first_pass") for r in runs]
    measures["first_pass_rate"] = sum(bool(v) for v in first) / len(runs)
    return {
        "runs": len(runs),
        "revs": sorted({r.get("rev", "?") for r in runs}),
        **summarize_models(runs),
        "checks": checks,
        "measures": measures,
    }


def summarize_models(runs: list[dict]) -> dict:
    stages = sorted({s for r in runs for s in r.get("models") or {}})
    return {
        "claude_versions": sorted({r["claude_version"] for r in runs if r.get("claude_version")}),
        "models": {s: sorted({m for r in runs for m in (r.get("models") or {}).get(s, [])}) for s in stages},
    }


def model_text(models: dict[str, list[str]] | None) -> str:
    """One name when every stage ran on the same model, else `stage model` pairs."""
    if not models:
        return "not recorded"
    if len({tuple(m) for m in models.values()}) == 1:
        return "/".join(next(iter(models.values())))
    return ", ".join(f"{stage} {'/'.join(m)}" for stage, m in sorted(models.items()))


def model_lines(cur: dict, base: dict | None) -> list[str]:
    now, was = cur.get("models") or {}, (base or {}).get("models") or {}
    versions = [", ".join((s or {}).get("claude_versions") or []) or "not recorded" for s in (cur, base)]
    lines = [
        f"claude: {versions[0]} (baseline {versions[1]})",
        f"models: {model_text(now)} (baseline {model_text(was)})",
    ]
    if base and not was:
        lines.append("NOTE the baseline has no model recorded: a difference below may come from the model")
    elif any(now[s] != was[s] for s in now.keys() & was.keys()):
        lines.append("NOTE different model than the baseline: a difference below may come from the model")
    return lines


def compare(cur: dict, base: dict | None, tolerance: float = TOLERANCE) -> tuple[list[str], int]:
    lines, rc = [f"runs: {cur['runs']}  rev: {', '.join(cur['revs'])}", *model_lines(cur, base)], EXIT_OK
    for c, rate in cur["checks"].items():
        ok = rate == 1.0
        lines.append(f"{'PASS' if ok else 'FAIL'} check {c} ({rate:.0%} of runs)")
        rc = rc if ok else EXIT_CHECK
    bm = (base or {}).get("measures", {})
    for m, v in cur["measures"].items():
        b = bm.get(m)
        if v is None or b is None:
            lines.append(f"     {m}: {v} (baseline {b})")
            continue
        regressed = m in LOWER_IS_BETTER and b > 0 and v > b * (1 + tolerance)
        regressed |= m == "first_pass_rate" and v < b - tolerance
        delta = f"{(v - b) / b:+.0%}" if b else "n/a"
        lines.append(f"{'WORSE' if regressed else '   ok'} {m}: {v} vs baseline {b} ({delta})")
        if regressed and rc == EXIT_OK:
            rc = EXIT_REGRESSION
    return lines, rc


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("results", nargs="+")
    ap.add_argument("--update-baseline", action="store_true", help="write the summary as the new baseline")
    ap.add_argument("--baseline", type=Path, default=BASELINE)
    a = ap.parse_args(argv)
    try:
        groups = by_task(load(a.results))
    except ValueError as e:
        print(f"ERROR {e}", file=sys.stderr)
        return EXIT_INPUT
    base_tasks = baseline_tasks(a.baseline)
    current = {task: summarize(runs) for task, runs in groups.items()}
    if a.update_baseline:
        failing = [t for t, s in current.items() if any(rate < 1.0 for rate in s["checks"].values())]
        if failing:
            print(
                f"refusing: a baseline needs every check passing in every run ({', '.join(failing)})",
                file=sys.stderr,
            )
            return EXIT_CHECK
        merged = base_tasks | current  # tasks not in this batch keep their baseline
        a.baseline.write_text(json.dumps({"tasks": merged}, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"baseline written for {', '.join(current)}: {a.baseline}")
        return EXIT_OK
    codes = []
    for task, summary in current.items():
        lines, rc = compare(summary, base_tasks.get(task))
        print(f"== {task}\n" + "\n".join(lines))
        if task not in base_tasks:
            print("no baseline for this task yet: review the runs, then rerun with --update-baseline")
        codes.append(rc)
    return EXIT_CHECK if EXIT_CHECK in codes else EXIT_REGRESSION if EXIT_REGRESSION in codes else EXIT_OK


def by_task(runs: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for r in runs:
        task = r.get("task") or DEFAULT_TASK
        groups.setdefault(LEGACY_TASK_IDS.get(task, task), []).append(r)
    return groups


def baseline_tasks(path: Path) -> dict[str, dict]:
    """{task: summary}; a pre-phase-2 single-task baseline counts as the default task."""
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("tasks", {DEFAULT_TASK: data})


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
