#!/usr/bin/env python3
"""Append-only review log: .speckit/<slug>/review.md keeps one entry per slice + review cycle.

Usage:
  persist_review.py [--root DIR] add <slug> S<k> <cycle> [--override "<reason>"]   review report on stdin
  persist_review.py [--root DIR] check <slug> --slices <n>    latest entry of S1..Sn must be approved
Cycle cap: MAX_REVIEW_CYCLES (factory rule). `--override` lifts it for one entry (cycle MAX+1..MAX_OVERRIDE_CYCLE) and
records `Override: <reason>` as the first body line; the reason is the user's/orchestrator's written justification.
Exit: 0 ok (re-adding an identical entry is a no-op), 1 check failed, 2 bad input,
      3 conflicting entry for that slice+cycle, 5 IO error.

Why this exists: the review stage has no Write tool, so it returns its report and the orchestrator
persists it here. Earlier slices' verdicts are never overwritten (resume + final gate read them).
Existing solutions checked: repo-specific format, stdlib only.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

MAX_REVIEW_CYCLES = 3
MAX_REVIEW_BYTES = 16384
MAX_OVERRIDE_CYCLE = 20  # hard ceiling even with --override
MAX_OVERRIDE_CHARS = 200
SLICE_RE = re.compile(r"^S[1-9]\d?$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
VERDICT_RE = re.compile(
    r"^(?:#+[ \t]+)?Verdict:[ \t]*(approved|changes-requested)\b", re.M
)  # anchored: a prose mention is no verdict
ENTRY_RE = re.compile(r"^## (S[1-9]\d?) cycle (\d+) -- Verdict: (approved|changes-requested)[ \t]*$", re.M)
SEPARATOR = "\n---\n"

EXIT_OK, EXIT_CHECK, EXIT_INPUT, EXIT_CONFLICT, EXIT_IO = 0, 1, 2, 3, 5


class Entry(NamedTuple):
    slice: str
    cycle: int
    verdict: str
    body: str


def clean_body(body: str) -> str:
    """LF-normalised, trimmed, without a trailing separator line (so parse(render(x)) == x)."""
    text = body.replace("\r\n", "\n").replace("\r", "\n").strip()
    while text.endswith(SEPARATOR.strip()):
        text = text[: -len(SEPARATOR.strip())].rstrip()
    return text


def parse_entries(text: str) -> list[Entry]:
    heads = list(ENTRY_RE.finditer(text))
    entries = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        entries.append(Entry(m.group(1), int(m.group(2)), m.group(3), clean_body(text[m.end() : end])))
    return entries


def render_entry(slice_: str, cycle: int, verdict: str, body: str) -> str:
    return f"## {slice_} cycle {cycle} -- Verdict: {verdict}\n\n{body}\n"


def check_cycle(cycle: int, override: str | None) -> str:
    """Error message for a cycle number ('' = fine). `override` (a reason) is valid only above the cap."""
    if override is None:
        return (
            ""
            if 1 <= cycle <= MAX_REVIEW_CYCLES
            else f"cycle {cycle} outside 1..{MAX_REVIEW_CYCLES} (--override REASON goes beyond)"
        )
    if not MAX_REVIEW_CYCLES < cycle <= MAX_OVERRIDE_CYCLE:
        return f"--override applies to cycles {MAX_REVIEW_CYCLES + 1}..{MAX_OVERRIDE_CYCLE}, got {cycle}"
    if not override.strip() or len(override.splitlines()) > 1 or len(override) > MAX_OVERRIDE_CHARS:
        return f"--override needs a single-line reason of 1..{MAX_OVERRIDE_CHARS} chars"
    return ""


def validate(slice_: str, cycle: int, body: str, override: str | None = None) -> tuple[str, str] | str:
    """(verdict, clean body) or an error message."""
    if not SLICE_RE.match(slice_):
        return f"bad slice {slice_!r} (want S1..S99)"
    if err := check_cycle(cycle, override):
        return err
    if len(body.encode("utf-8")) > MAX_REVIEW_BYTES:
        return f"body over {MAX_REVIEW_BYTES} bytes"
    body = clean_body(body)
    found = VERDICT_RE.search(body)
    if not found:
        return "body has no 'Verdict: approved|changes-requested' line (must start the line)"
    if ENTRY_RE.search(body):
        return "body contains a review-log entry header"
    return found.group(1), (f"Override: {override.strip()}\n\n{body}" if override is not None else body)


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".review-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(text.encode("utf-8"))
        os.replace(tmp, path)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def add(path: Path, slice_: str, cycle: int, body: str, override: str | None = None) -> int:
    checked = validate(slice_, cycle, body, override)
    if isinstance(checked, str):
        print(f"persist_review: {checked}", file=sys.stderr)
        return EXIT_INPUT
    verdict, body = checked
    try:
        existing = read_text(path)
        for e in parse_entries(existing):
            if (e.slice, e.cycle) == (slice_, cycle):
                same = (e.verdict, e.body) == (verdict, body)
                if not same:
                    print(f"persist_review: {slice_} cycle {cycle} already recorded differently", file=sys.stderr)
                return EXIT_OK if same else EXIT_CONFLICT
        head = existing if existing else f"# Review log: {path.parent.name}\n"
        write_atomic(path, head.rstrip("\n") + "\n" + SEPARATOR + "\n" + render_entry(slice_, cycle, verdict, body))
    except (OSError, UnicodeError) as err:
        print(f"persist_review: {err}", file=sys.stderr)
        return EXIT_IO
    return EXIT_OK


def check(path: Path, slices: int) -> tuple[int, list[str]]:
    """Latest (highest cycle) entry of each S1..S<slices> must be approved."""
    latest: dict[str, Entry] = {}
    for e in parse_entries(read_text(path)):
        if e.slice not in latest or e.cycle > latest[e.slice].cycle:
            latest[e.slice] = e
    problems = []
    for k in range(1, slices + 1):
        last = latest.get(f"S{k}")
        if last is None:
            problems.append(f"S{k}: no review entry")
        elif last.verdict != "approved":
            problems.append(f"S{k}: latest cycle {last.cycle} is {last.verdict}")
    return (EXIT_CHECK if problems else EXIT_OK), problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_add = sub.add_parser("add")
    p_add.add_argument("slug")
    p_add.add_argument("slice")
    p_add.add_argument("cycle", type=int)
    p_add.add_argument(
        "--override", metavar="REASON", help=f"allow cycle > {MAX_REVIEW_CYCLES}; recorded as 'Override: REASON'"
    )
    p_chk = sub.add_parser("check")
    p_chk.add_argument("slug")
    p_chk.add_argument("--slices", type=int, required=True)
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return EXIT_INPUT
    if not SLUG_RE.match(args.slug):
        print(f"persist_review: bad slug {args.slug!r}", file=sys.stderr)
        return EXIT_INPUT
    path = args.root / ".speckit" / args.slug / "review.md"
    if args.cmd == "add":
        raw = sys.stdin.buffer.read(MAX_REVIEW_BYTES + 2)  # bounded read; > limit is rejected by validate
        try:
            return add(path, args.slice, args.cycle, raw.decode("utf-8"), args.override)
        except UnicodeError:
            print("persist_review: stdin is not UTF-8", file=sys.stderr)
            return EXIT_INPUT
    if args.slices < 1:
        print("persist_review: --slices must be >= 1", file=sys.stderr)
        return EXIT_INPUT
    try:
        code, problems = check(path, args.slices)
    except (OSError, UnicodeError) as err:
        print(f"persist_review: {err}", file=sys.stderr)
        return EXIT_IO
    for line in problems:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
