#!/usr/bin/env python3
"""Scan files for secrets / private data using tools/security/secret-rules.json.

Usage:
  scan_secrets.py [--rules FILE] [path ...]     # no paths -> every tracked text file
Exit: 0 clean, 1 findings (printed as path:line [rule-id] description; the matched
value is never echoed), 2 usage/tooling error.

Existing solutions checked: gitleaks (needs a Go toolchain when run via pre-commit on
Windows) and detect-secrets (baseline file + plugin API; no rule format shareable with the
PreToolUse guard). Kept hand-rolled: stdlib regex scanning so one rules file drives the
pre-commit hook, the markdown test and tools/guard. pre-commit's detect-private-key stays on.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

DEFAULT_RULES = Path(__file__).with_name("secret-rules.json")
MAX_BYTES = 2_000_000


class Finding(NamedTuple):
    path: str
    line: int
    rule_id: str
    description: str


class Scanner:
    def __init__(self, rules_file: Path = DEFAULT_RULES) -> None:
        cfg = json.loads(rules_file.read_text(encoding="utf-8"))
        self.allow_marker: str = cfg["allow_marker"]
        self.rules = [(r["id"], r["description"], re.compile(r["regex"])) for r in cfg["rules"]]

    def scan_text(self, text: str, path: str = "<text>") -> list[Finding]:
        findings: set[Finding] = set()
        lines = text.splitlines()
        for rule_id, desc, rx in self.rules:
            for m in rx.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                line = lines[line_no - 1] if line_no <= len(lines) else ""
                if self.allow_marker in line:
                    continue
                findings.add(Finding(path, line_no, rule_id, desc))
        return sorted(findings, key=lambda f: (f.path, f.line, f.rule_id))

    def scan_file(self, path: Path) -> list[Finding]:
        try:
            if path.stat().st_size > MAX_BYTES:
                return []
            text = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return []
        return self.scan_text(text, path.as_posix())


def tracked_files() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout
    return [Path(p) for p in out.decode("utf-8").split("\0") if p]


def scan_paths(scanner: Scanner, paths: Iterable[Path]) -> list[Finding]:
    found: list[Finding] = []
    for p in paths:
        if p.is_file():
            found.extend(scanner.scan_file(p))
    return found


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    ap.add_argument("paths", nargs="*", type=Path)
    args = ap.parse_args(argv)
    try:
        scanner = Scanner(args.rules)
        paths = args.paths or tracked_files()
    except (OSError, ValueError, KeyError, re.error, subprocess.CalledProcessError) as e:
        print(f"scan_secrets: {e}", file=sys.stderr)
        return 2
    findings = scan_paths(scanner, paths)
    for f in findings:
        print(f"{f.path}:{f.line} [{f.rule_id}] {f.description}")
    if findings:
        print(
            f"{len(findings)} finding(s). Remove the value, "
            f"or append '{scanner.allow_marker}' to a deliberate fixture line.",
            file=sys.stderr,
        )
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
