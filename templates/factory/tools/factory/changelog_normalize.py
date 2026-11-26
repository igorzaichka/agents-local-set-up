#!/usr/bin/env python3
"""Merge duplicate `### <group>` headings in CHANGELOG.md `## [Unreleased]`.

Usage: changelog_normalize.py (--check | --fix) <CHANGELOG.md>
Exit: 0 clean / fixed / file missing / no [Unreleased]; 1 --check found duplicates (lines on stdout);
      2 bad args or file > MAX_CHANGELOG_BYTES; 5 IO error.

Why: CHANGELOG.md is `merge=union` (.gitattributes) so parallel factory runs keep each other's bullets, but a union
of two `### Added` blocks leaves the heading twice and markdownlint MD024 fails the merge gate. Run by
tools/merge-worktree.sh before the gate, by the orchestrator after its CHANGELOG edit, and as a pre-commit check.
Only the [Unreleased] block is rewritten, and only when it has a duplicate heading or bullet; released sections and
the header stay byte-identical.
Existing solutions checked: python-kacl (PyPI; kacl-verify flags but never merges duplicate groups, adds a dep and a
stash workflow) -> stdlib.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

MAX_CHANGELOG_BYTES = 1024 * 1024
GROUP_ORDER = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")  # Keep a Changelog 1.1.0
UNRELEASED_RE = re.compile(r"^## \[Unreleased\]\s*$")
SECTION_RE = re.compile(r"^## ")
GROUP_RE = re.compile(r"^### (.+?)\s*$")
BULLET_RE = re.compile(r"^[-*] ")
EXIT_OK, EXIT_CHECK, EXIT_INPUT, EXIT_IO = 0, 1, 2, 5


class Block(NamedTuple):
    start: int  # index of the first line after `## [Unreleased]`
    end: int  # index of the next `## ` line (len(lines) at EOF)
    preamble: list[str]  # non-blank lines before the first group
    groups: dict[str, list[str]]  # group -> items (bullet + its continuation lines), first-seen order
    problems: list[tuple[int, str]]  # (1-based line, message) for duplicate headings / bullets


def _unreleased(lines: list[str]) -> tuple[int, int] | None:
    start = next((i + 1 for i, line in enumerate(lines) if UNRELEASED_RE.match(line)), None)
    if start is None:
        return None
    end = next((i for i in range(start, len(lines)) if SECTION_RE.match(lines[i])), len(lines))
    return start, end


def _items(lines: list[str], first: int) -> list[tuple[int, str]]:
    """(line index, text) per bullet with its continuation lines; blank lines separate, nothing else is lost."""
    items: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        if BULLET_RE.match(line) or not items or i == 0 or not lines[i - 1].strip():
            items.append((first + i, line))
        else:
            items[-1] = (items[-1][0], items[-1][1] + line)
    return items


def parse(lines: list[str]) -> Block | None:
    span = _unreleased(lines)
    if span is None:
        return None
    start, end = span
    heads = [i for i in range(start, end) if GROUP_RE.match(lines[i])]
    preamble = [ln for ln in lines[start : heads[0] if heads else end] if ln.strip()]
    groups: dict[str, list[str]] = {}
    problems: list[tuple[int, str]] = []
    for k, h in enumerate(heads):
        name = GROUP_RE.match(lines[h])[1]  # type: ignore[index]  # heads only holds GROUP_RE lines
        if name in groups:
            problems.append((h + 1, f'duplicate heading "### {name}" in [Unreleased]'))
        group = groups.setdefault(name, [])
        stop = heads[k + 1] if k + 1 < len(heads) else end
        for i, item in _items(lines[h + 1 : stop], h + 1):
            if item.rstrip() in (g.rstrip() for g in group):
                problems.append((i + 1, f'duplicate bullet under "### {name}"'))
            else:
                group.append(item)
    return Block(start, end, preamble, groups, problems)


def _render(block: Block, at_eof: bool) -> list[str]:
    order = [g for g in GROUP_ORDER if g in block.groups] + [g for g in block.groups if g not in GROUP_ORDER]
    out = ["\n", *block.preamble, *(["\n"] if block.preamble else [])]
    for name in order:
        out += [
            f"### {name}\n",
            "\n",
            *(item if item.endswith("\n") else item + "\n" for item in block.groups[name]),
            "\n",
        ]
    if at_eof and out[-1] == "\n":
        out.pop()
    return out


def normalize(text: str) -> str:
    """Text with duplicate [Unreleased] groups/bullets merged; unchanged (same object) when there is nothing to fix."""
    block = parse(text.splitlines(keepends=True))
    if block is None or not block.problems:
        return text
    lines = text.replace("\r\n", "\n").splitlines(keepends=True)
    block = parse(lines)
    if block is None:  # unreachable: same text modulo EOL, the [Unreleased] heading is still there
        return text
    return "".join(lines[: block.start] + _render(block, block.end == len(lines)) + lines[block.end :])


def duplicate_headings(text: str) -> list[int]:
    block = parse(text.splitlines(keepends=True))
    return [line for line, msg in (block.problems if block else []) if msg.startswith("duplicate heading")]


def _write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".changelog-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--fix", action="store_true")
    ap.add_argument("path")
    args = ap.parse_args(argv)  # bad args -> SystemExit(2)
    path = Path(args.path)
    try:
        if not path.is_file():
            return EXIT_OK
        if path.stat().st_size > MAX_CHANGELOG_BYTES:
            print(f"{path}: larger than MAX_CHANGELOG_BYTES ({MAX_CHANGELOG_BYTES}), refusing", file=sys.stderr)
            return EXIT_INPUT
        text = path.read_text(encoding="utf-8")
        block = parse(text.splitlines(keepends=True))
        if block is None or not block.problems:
            return EXIT_OK
        if args.check:
            for line, msg in block.problems:
                print(f"{path}:{line}: {msg}")
            return EXIT_CHECK
        _write(path, normalize(text))
    except (OSError, UnicodeDecodeError) as e:
        print(f"{path}: {e}", file=sys.stderr)
        return EXIT_IO
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
