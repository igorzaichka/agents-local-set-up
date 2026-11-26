#!/usr/bin/env python3
"""Rewrite an agent-written text file to LF line endings (PostToolUse format hook).

Usage: to_lf.py <file> [--root DIR]     always exit 0 (a hook must never block a write)

Why: agents on Windows write CRLF; the pre-commit `mixed-line-ending --fix=lf` hook then rewrites files in the
merge gate and fails its first run. Fixing at write time keeps the tree LF from the start (`.gitattributes`
`* text=auto eol=lf` only normalises what git stores, not the working copy the gate checks).
Existing solutions checked: pre-commit-hooks `mixed-line-ending` (stays the gate, but runs at commit time, not on
write), `dos2unix` (not installed on Windows/Git Bash by default) -> stdlib, ~40 lines.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MAX_LF_FIX_BYTES = 5 * 1024 * 1024  # larger files are skipped with a warning (agents never write those by hand)
BINARY_SNIFF_BYTES = 8192  # NUL in the first 8 KiB = binary (git's own heuristic)
CRLF_SUFFIXES = frozenset({".bat", ".cmd", ".ps1"})  # Windows scripts keep CRLF (pre-commit excludes them too)
ROOT = Path(__file__).resolve().parents[2]


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def to_lf(path: Path, root: Path) -> str:
    """Convert CRLF / lone CR to LF in place.

    Status: fixed | unchanged | skipped-binary | skipped-size |
    skipped-outside | skipped-crlf-type | missing | unwritable. Writes only when the bytes change.
    """
    path = path.resolve()
    if not _inside(path, root.resolve()):
        return "skipped-outside"
    if path.suffix.lower() in CRLF_SUFFIXES:
        return "skipped-crlf-type"
    try:
        if not path.is_file():
            return "missing"
        if path.stat().st_size > MAX_LF_FIX_BYTES:
            return "skipped-size"
        data = path.read_bytes()
    except OSError:
        return "missing"
    if b"\0" in data[:BINARY_SNIFF_BYTES]:
        return "skipped-binary"
    fixed = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if fixed == data:
        return "unchanged"
    try:
        path.write_bytes(fixed)
    except OSError:
        return "unwritable"
    return "fixed"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("file")
    ap.add_argument("--root", default=str(ROOT))
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return 0
    status = to_lf(Path(args.file), Path(args.root))
    if status == "skipped-size":
        print(
            f"[to_lf] {args.file}: larger than MAX_LF_FIX_BYTES ({MAX_LF_FIX_BYTES}), line endings not fixed",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
