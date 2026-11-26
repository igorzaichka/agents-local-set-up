#!/usr/bin/env python3
"""Summarize an `opencode run --format json` event log for pipeline evals.

    python -I tools/opencode-eval-summary.py <events.jsonl> [--tail N]

Prints event counts, every stage dispatch (subagent, duration, first lines of its result),
token totals and the last N tool/text events. Python stdlib only.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("events")
    ap.add_argument("--tail", type=int, default=15)
    args = ap.parse_args()
    # Windows consoles/redirects default to cp1252; `python -I` ignores PYTHONIOENCODING.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    counts: collections.Counter[str] = collections.Counter()
    tail: list[str] = []
    tokens_in = tokens_out = 0
    with open(args.events, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = event.get("type", "?")
            counts[kind] += 1
            part = event.get("part") or {}
            if kind == "step_finish":
                tok = part.get("tokens") or {}
                tokens_in += int(tok.get("input", 0)) + int((tok.get("cache") or {}).get("read", 0))
                tokens_out += int(tok.get("output", 0))
            elif kind == "tool_use":
                state = part.get("state") or {}
                inp = state.get("input") or {}
                if part.get("tool") == "task":
                    t = state.get("time") or {}
                    secs = (t.get("end", 0) - t.get("start", 0)) / 1000
                    result = str(state.get("output", "")).replace("\n", " ")[:300]
                    print(f"STAGE {inp.get('subagent_type')} {secs:.0f}s status={state.get('status')} | {result}")
                target = inp.get("command") or inp.get("filePath") or inp.get("subagent_type") or ""
                tail.append(f"tool {part.get('tool')} {state.get('status')} {str(target)[:110]}".replace("\n", " "))
            elif kind == "text":
                tail.append("text: " + str(part.get("text", ""))[:200].replace("\n", " "))
    print("events:", dict(counts))
    print(f"orchestrator tokens: in={tokens_in} out={tokens_out}")
    print("\n".join(tail[-args.tail :]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
