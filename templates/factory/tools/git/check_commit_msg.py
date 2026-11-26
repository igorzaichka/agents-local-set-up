#!/usr/bin/env python3
"""Commit message gate : non-empty subject on `main`, attribution ban on every branch.

Usage: check_commit_msg.py <msgfile> [--branch NAME]
Exit: 0 ok, 1 rejected or unreadable file; one `commit-msg: <reason>` line per error.
Branch defaults to `git symbolic-ref`; unknown (detached, no git) follows the task-branch rules.
Used by the pre-commit commit-msg hook and tools/merge-worktree.sh (`--branch main`): one rule source.
Stdlib only; gitlint/commitizen/conventional-pre-commit rejected (grammar differs, no branch-conditional rule).
"""

from __future__ import annotations

import argparse
import io
import re
import shutil
import subprocess
import sys
from pathlib import Path

MAIN_BRANCH = "main"
SCISSORS = "# ------------------------ >8 ------------------------"
ATTRIBUTION_RES: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.I | re.M)
    for p in (
        r"^\s*(co-authored-by|generated-by|assisted-by)\s*:",
        r"generated (with|by)\b",
        r"\bai[- ](generated|assisted)\b",
        "\U0001f916",
        # path forms (.claude/, CLAUDE.md) are allowed: no name directly after [\w./-] or before [\w./]
        r"(?<![\w./-])(claude|anthropic|chatgpt|openai|copilot)(?![\w./])",
        r"\bgpt-?\d",
    )
)


def clean(raw: str) -> str:
    """Message as git would store it: cut at the scissors line, drop `#` comment lines, strip."""
    kept: list[str] = []
    for line in raw.splitlines():
        if line.rstrip() == SCISSORS:
            break
        if not line.startswith("#"):
            kept.append(line)
    return "\n".join(kept).strip()


def subject_ok(subject: str) -> bool:
    return subject.strip() != ""


def subject_error() -> str:
    return "subject must not be empty"


def check(raw: str, branch: str | None) -> list[str]:
    msg = clean(raw)
    errs = [
        f"attribution forbidden: {line}" for line in msg.splitlines() if any(r.search(line) for r in ATTRIBUTION_RES)
    ]
    subject = msg.split("\n", 1)[0]
    if branch == MAIN_BRANCH and not subject_ok(subject):
        errs.append(subject_error())
    return errs


def current_branch() -> str | None:
    git = shutil.which("git")
    if git is None:
        return None
    try:
        r = subprocess.run(
            [git, "symbolic-ref", "--quiet", "--short", "HEAD"], capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    out = r.stdout.strip()
    return out if r.returncode == 0 and out else None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("msgfile")
    ap.add_argument("--branch", default=None)
    args = ap.parse_args(argv[1:])
    # Windows console/pipe codepage (cp1252) cannot encode U+FFFD or emoji echoed from the message.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        raw = Path(args.msgfile).read_text(encoding="utf-8", errors="replace")
    except OSError:
        print(f"commit-msg: cannot read {args.msgfile}")
        return 1
    branch = args.branch if args.branch is not None else current_branch()
    errs = check(raw, branch)
    for e in errs:
        print(f"commit-msg: {e}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
