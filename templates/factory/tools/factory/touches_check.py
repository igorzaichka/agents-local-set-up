#!/usr/bin/env python3
"""List the files a task changed that its `Touches:` entries do not cover. A report, never a gate.

Usage: touches_check.py [--repo DIR] [--base REF] [--touches "a, b/" | --task FILE|-]
  Entries come from --touches, or from the `Touches:` line(s) of the task text (--task, default stdin).
  Changed = committed, uncommitted and untracked vs --base (default: merge-base of main and HEAD).
Exit: 0 all covered, or no `Touches:` list; 1 files outside (one `outside Touches: <path>` line each); 2 bad input.

Why: the backlog-runner starts tasks in parallel on the word of these lists and nothing checked them afterwards.
Entries cover files by the backlog-runner's overlap rule (OVERLAP_RULE; a test keeps both texts equal): `*` and `?`
stay within one path segment, `**` crosses, brackets are literal.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

OVERLAP_RULE = "same path, or a dir/glob entry covering the other's path"
# Bookkeeping every task writes (specs and lessons, board files, changelog): never listed in `Touches:`.
EXEMPT = (".speckit/", "backlog/", "CHANGELOG.md")
TOUCHES_RE = re.compile(r"^[\s*_-]*Touches[*_]*:[*_]*(.*)$")
GLOB_RE = re.compile(r"(\*\*/|\*\*|\*|\?)")
GLOB = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
GIT_TIMEOUT = 60


def split_entries(value: str) -> list[str]:
    entries = (e.strip().strip("`").replace("\\", "/").removeprefix("./") for e in value.split(","))
    return [e for e in entries if e]


def parse_task(text: str) -> list[str]:
    """Entries of every `Touches:` line; a line ending in a comma continues on the next one."""
    entries: list[str] = []
    more = False
    for line in text.splitlines():
        match = TOUCHES_RE.match(line)
        if match or more:
            value = (match[1] if match else line).strip()
            entries += split_entries(value)
            more = value.endswith(",")
    return entries


def covers(entry: str, path: str) -> bool:
    """OVERLAP_RULE for one changed file: the entry matches the path itself or one of its parent dirs."""
    parts = GLOB_RE.split(entry.rstrip("/"))
    pattern = "".join(GLOB.get(part, re.escape(part)) for part in parts)
    return re.fullmatch(pattern + "(?:/.*)?", path) is not None


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, encoding="utf-8", timeout=GIT_TIMEOUT
    )
    return out.stdout


def changed_files(repo: Path, base: str | None) -> list[str]:
    """Paths relative to the repo root; a rename counts as both of its paths."""
    root = Path(git(repo, "rev-parse", "--show-toplevel").strip())
    base = base or git(root, "merge-base", "main", "HEAD").strip()
    tracked = git(root, "diff", "--name-only", "--no-renames", "-z", "--end-of-options", base, "--")
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    return sorted({f for f in (tracked + untracked).split("\0") if f})


def read_task(source: str) -> str:
    if source != "-":
        return Path(source).read_text(encoding="utf-8", errors="replace")
    return "" if sys.stdin.isatty() else sys.stdin.buffer.read().decode("utf-8", "replace")


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0] if __doc__ else None)
    ap.add_argument("--repo", type=Path, default=Path.cwd())
    ap.add_argument("--base")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--touches")
    group.add_argument("--task", default="-")
    args = ap.parse_args(argv)
    try:
        entries = split_entries(args.touches) if args.touches is not None else parse_task(read_task(args.task))
        if not entries:
            print("touches: no `Touches:` list, nothing to check")
            return 0
        files = changed_files(args.repo, args.base)
    except subprocess.CalledProcessError as exc:
        print(f"touches: git: {' '.join((exc.stderr or '').split())[:200]}", file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError, subprocess.TimeoutExpired) as exc:
        print(f"touches: {exc}", file=sys.stderr)
        return 2
    outside = [f for f in files if not any(covers(e, f) for e in (*EXEMPT, *entries))]
    for path in outside:
        print(f"outside Touches: {path}")
    if not outside:
        print(f"touches: ok ({len(files)} changed files)")
    return 1 if outside else 0


if __name__ == "__main__":
    sys.exit(main())
