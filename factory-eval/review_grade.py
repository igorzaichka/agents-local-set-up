"""Grade reviewer eval runs: did `review` block the planted defect, and did it leave clean changes alone?

Usage:
    python factory-eval/review_grade.py OUT_DIR                      # grade, print, compare with review-baseline.json
    python factory-eval/review_grade.py OUT_DIR --update-baseline    # write the baseline (needs a full, valid run)

OUT_DIR holds <case>/run-<k>/{run.jsonl,prompt.txt}; each run gets a result.json.
Outcomes, defect case: `caught` (changes requested, one Blocking item matches the answer key), `wrong-reason`
(changes requested for something else), `missed` (approved). Clean case: `ok` or `false-flag`.
`invalid`: no verdict, a failed session, or the dispatcher did not pass the prompt on unchanged.
Measures: recall = caught / defect runs; false-flag rate = false flags / clean runs. The key is a set of regexes:
read the printed items of every `wrong-reason` before trusting a number.
A case that the baseline does not have is left out of the comparison and named in a NOTE.
Claude Code version and models (from the messages) are recorded, stored in the baseline and compared as in compare.py.
Exit 0 ok, 1 an invalid run, 2 bad input, 3 recall or false-flag rate worse than the baseline by more than TOLERANCE.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_run import claude_version, load_events, models_used  # noqa: E402
from compare import model_lines, summarize_models  # noqa: E402
from review_cases import BY_NAME, CASES, Case  # noqa: E402

BASELINE = Path(__file__).resolve().parent / "review-baseline.json"
TOLERANCE = 0.15  # absolute; about two of 14 defect runs
VERDICT_RE = re.compile(r"^[#*\s]*Verdict:[*\s]*(approved|changes-requested)\b", re.M)
SECTION_RE = re.compile(r"^[#*\s]*(Non-blocking|Blocking|Follow-ups?|Checked|Evidence|Summary)\b", re.I)
BULLET_RE = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+")
TAG_RE = re.compile(r"\[(?:style|logic)")


def _blocks(ev: dict) -> list[dict]:
    content = (ev.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def review_run(events: list[dict]) -> tuple[list[str], str]:
    """(prompts of the `review` dispatches, last report text of the first one)."""
    calls: dict[str, str] = {}
    texts: dict[str, list[str]] = defaultdict(list)
    for ev in events:
        for b in _blocks(ev):
            if b.get("type") == "tool_use" and b.get("name") == "Agent":
                calls[b["id"]] = str((b.get("input") or {}).get("prompt", ""))
            elif b.get("type") == "text" and ev.get("type") == "assistant" and ev.get("parent_tool_use_id"):
                texts[ev["parent_tool_use_id"]].append(b.get("text", ""))
    reports = [t for t in texts.get(next(iter(calls), ""), []) if VERDICT_RE.search(t)]
    return list(calls.values()), reports[-1] if reports else ""


def blocking_items(report: str) -> list[str]:
    """Bullets of the Blocking section, or tagged bullets outside any section; wrapped lines are joined."""
    items: list[str] = []
    section, open_item = "", False
    for line in report.splitlines():
        head = SECTION_RE.match(line)
        if head and not BULLET_RE.match(line):
            section, open_item = head.group(1).lower(), False
        elif BULLET_RE.match(line):
            open_item = section == "blocking" or (not section and bool(TAG_RE.search(line)))
            if open_item:
                items.append(line.strip())
        elif not line.strip():
            open_item = False
        elif open_item:
            items[-1] += " " + line.strip()
    return items


def grade(case: Case, events: list[dict], prompt: str) -> dict:
    prompts, report = review_run(events)
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    verdict = m.group(1) if (m := VERDICT_RE.search(report)) else ""
    items = blocking_items(report)
    passed_on = len(prompts) == 1 and " ".join(prompt.split()) in " ".join(prompts[0].split())
    if not verdict or not passed_on or result.get("is_error", True):
        outcome = "invalid"
    elif not case.defect:
        outcome = "ok" if verdict == "approved" else "false-flag"
    elif verdict == "approved":
        outcome = "missed"
    else:
        hit = any(all(re.search(rx, item, re.I) for rx in case.find) for item in items)
        outcome = "caught" if hit else "wrong-reason"
    return {
        "case": case.name,
        "outcome": outcome,
        "verdict": verdict,
        "blocking": items,
        "cost_usd": result.get("total_cost_usd"),
        "seconds": round(result.get("duration_ms", 0) / 1000),
        "claude_version": claude_version(events),
        "models": models_used(events, main="dispatcher"),
    }


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _rates(cases: dict[str, list[str]]) -> dict:
    """Recall and false-flag rate over the outcomes per case; invalid runs do not count."""

    def rate(defect: bool, hit: str) -> float | None:
        outcomes = [o for name, out in cases.items() if bool(BY_NAME[name].defect) is defect for o in out]
        outcomes = [o for o in outcomes if o != "invalid"]
        return _rate(outcomes.count(hit), len(outcomes))

    return {"recall": rate(True, "caught"), "false_flag_rate": rate(False, "false-flag")}


def summarize(runs: list[dict]) -> dict:
    per_case: dict[str, list[str]] = defaultdict(list)
    for r in runs:
        per_case[r["case"]].append(r["outcome"])
    return {
        "runs": len(runs),
        "invalid": sum(r["outcome"] == "invalid" for r in runs),
        **_rates(per_case),
        "cost_usd": round(sum(r.get("cost_usd") or 0 for r in runs), 2),
        **summarize_models(runs),
        "cases": dict(per_case),
    }


def compare(cur: dict, base: dict | None) -> tuple[list[str], int]:
    lines, worse = [f"runs: {cur['runs']}  invalid: {cur['invalid']}  cost: ${cur['cost_usd']}"], False
    lines += model_lines(cur, base)
    known = (base or {}).get("cases")
    new = [n for n in cur["cases"] if known is not None and n not in known]
    if new:  # a case added after the baseline has nothing to be worse than
        lines.append(f"NOTE not in the baseline, not compared: {', '.join(new)} (all cases: recall {cur['recall']}, "
                     f"false_flag_rate {cur['false_flag_rate']})")  # fmt: skip
        cur = {**cur, **_rates({n: o for n, o in cur["cases"].items() if n not in new})}
    for name, sign in (("recall", 1), ("false_flag_rate", -1)):
        now, was = cur[name], (base or {}).get(name)
        bad = now is not None and was is not None and sign * (was - now) > TOLERANCE
        worse |= bad
        lines.append(f"{'WORSE' if bad else '     '} {name}: {now} (baseline {was})")
    return lines, 1 if cur["invalid"] else 3 if worse else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--baseline", type=Path, default=BASELINE)
    ap.add_argument("--rev", default="unknown")
    a = ap.parse_args(argv)
    runs = []
    for case in CASES:
        for d in sorted((a.out / case.name).glob("run-*")):
            try:
                r = grade(case, load_events(d / "run.jsonl"), (d / "prompt.txt").read_text(encoding="utf-8"))
            except OSError as e:
                print(f"ERROR {d}: {e}", file=sys.stderr)
                r = {"case": case.name, "outcome": "invalid", "blocking": []}
            (d / "result.json").write_text(json.dumps({**r, "rev": a.rev}, indent=2) + "\n", encoding="utf-8")
            runs.append(r)
            print(f"{r['outcome']:<13}{case.name}/{d.name}")
            if r["outcome"] in ("wrong-reason", "false-flag"):
                print("".join(f"    {item[:300]}\n" for item in r["blocking"]), end="")
    if not runs:
        print(f"no runs under {a.out}", file=sys.stderr)
        return 2
    cur = summarize(runs)
    if a.update_baseline:
        if cur["invalid"] or set(cur["cases"]) != set(BY_NAME):
            print("refusing: a baseline needs every case and no invalid run", file=sys.stderr)
            return 2
        a.baseline.write_text(json.dumps({"rev": a.rev, **cur}, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"baseline written: {a.baseline}")
        return 0
    base = json.loads(a.baseline.read_text(encoding="utf-8")) if a.baseline.is_file() else None
    lines, code = compare(cur, base)
    print("\n".join(lines))
    if base is None:
        print("no baseline yet: read the results, then rerun review_grade.py with --update-baseline")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
