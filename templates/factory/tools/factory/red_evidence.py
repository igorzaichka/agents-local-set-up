#!/usr/bin/env python3
"""Test-first proof for one dev run: did a test step go red before the stage stopped?

Usage: red_evidence.py < SubagentStop-hook-payload.json   (called by .claude/hooks/dev-stop-verify.sh)

Reads the dev run's own transcript (`agent_transcript_path`) and looks for a verify runner test
step that FAILED (`FAIL test...` line in a tool result). A run that never saw a red test wrote the
code before (or together with) its tests. Exemption: the stage's last message has a line
`Red: n/a -- <reason>` (style-only fix cycle, or no behaviour in scope: docs/config only); review
judges the reason.
Exit: 0 red seen or exempt (prints the evidence line), 1 no red seen, 2 bad input (hook allows).

Why this exists: "write test -> confirm red -> code" was a prompt rule only; a recorded run showed
dev writing tests + code in one command and never running the tests red. Existing solutions
checked: harness hooks give the transcript path but no TDD check; stdlib only.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RED_RE = re.compile(
    r"^\s*FAIL (test[\w-]*)\b(?!.*timed out after).*$", re.M
)  # verify.sh test step, e.g. `FAIL test -- ...`
EXEMPT_RE = re.compile(r"^\s*\**Red:\**\s*n/a\s*--\s*(\S.{2,})$", re.M | re.I)
MAX_TRANSCRIPT_BYTES = 64 * 1024 * 1024
EXIT_OK, EXIT_NO_RED, EXIT_INPUT = 0, 1, 2


def tool_results(line: str) -> list[str]:
    """Texts of the tool results in one transcript line (non-JSON / other lines -> [])."""
    try:
        ev = json.loads(line)
    except ValueError:
        return []
    content = (ev.get("message") or {}).get("content") if isinstance(ev, dict) else None
    out = []
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "tool_result":
            c = block.get("content")
            if isinstance(c, str):
                out.append(c)
            elif isinstance(c, list):
                out += [x.get("text", "") for x in c if isinstance(x, dict)]
    return out


def find_red(transcript: Path) -> str | None:
    if transcript.stat().st_size > MAX_TRANSCRIPT_BYTES:
        raise ValueError("transcript too large")
    for line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
        for text in tool_results(line):
            m = RED_RE.search(text)
            if m:
                return m.group(0).strip()
    return None


def main() -> int:
    sys.stdout.reconfigure(errors="replace")  # Windows: an arrow in the reason is not in the console code page
    try:
        payload = json.load(sys.stdin.buffer)  # bytes: UTF-8 whatever the console code page is
        transcript = Path(payload["agent_transcript_path"])
    except (ValueError, KeyError, TypeError):
        print("red_evidence: no agent_transcript_path in payload", file=sys.stderr)
        return EXIT_INPUT
    exempt = EXEMPT_RE.search(payload.get("last_assistant_message") or "")
    if exempt:
        print(f"Red: n/a -- {exempt.group(1).strip()}")
        return EXIT_OK
    try:
        red = find_red(transcript)
    except (OSError, ValueError) as e:
        print(f"red_evidence: {e}", file=sys.stderr)
        return EXIT_INPUT
    if red:
        print(f"Red: {red}")
        return EXIT_OK
    return EXIT_NO_RED


if __name__ == "__main__":
    sys.exit(main())
