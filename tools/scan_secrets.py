"""Scan text files for secrets, tokens and personal info.

Usage:
    python tools/scan_secrets.py            # all tracked + untracked, non-ignored files
    python tools/scan_secrets.py FILE...    # given files (pre-commit passes staged files)

Works from any repo: the scan target is the git toplevel of the current directory
(fallback: the current directory). Relative FILE args resolve against the current
directory, absolute ones are used as-is; reported paths are relative to the target.
Rules and denylist always load from this tool's own repo (shared policy).

Rules: tools/secret-rules.json. Personal literals (names, emails, hostnames)
go one per line in .secret-denylist (gitignored) or in env SECRET_SCAN_DENYLIST
(separated by ';'); LICENSE files may contain them (copyright holder). A line containing
"secret-scan: allow" is skipped.
Exit 0 clean, 1 findings. Matches are printed masked.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # policy repo: rules + denylist, not the scan target
RULES_FILE = ROOT / "tools" / "secret-rules.json"
DENYLIST_FILE = ROOT / ".secret-denylist"
ALLOW_MARKER = "secret-scan: allow"
SKIP_FILES = {"tools/secret-rules.json", "uv.lock"}  # regex source / package hashes, not data
SENSITIVE_NAMES = {".credentials.json", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"}
ENV_TEMPLATES = {".env.example", ".env.sample", ".env.template"}
LICENSE_NAMES = {"license", "license.md", "license.txt"}  # holder name is meant to be public


def load_rules() -> list[tuple[str, re.Pattern[str]]]:
    data = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    rules = [(r["id"], re.compile(r["pattern"])) for r in data["rules"]]
    for literal in load_denylist():
        rules.append(("denylist", re.compile(re.escape(literal), re.IGNORECASE)))
    return rules


def load_denylist(file: Path = DENYLIST_FILE, env: str = "SECRET_SCAN_DENYLIST") -> list[str]:
    items: list[str] = []
    if file.is_file():
        items += file.read_text(encoding="utf-8").splitlines()
    items += os.environ.get(env, "").split(";")
    return [i.strip() for i in items if i.strip() and not i.strip().startswith("#")]


def mask(s: str) -> str:
    return s[:4] + "*" * max(len(s) - 4, 0) if len(s) > 6 else "*" * len(s)


def scan_text(text: str, rules) -> list[tuple[int, str, str]]:
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARKER in line:
            continue
        for rule_id, rx in rules:
            m = rx.search(line)
            if m:
                found.append((n, rule_id, mask(m.group(0))))
    return found


def target_root() -> Path:
    """Git toplevel of the current directory; the current directory if not in a repo."""
    cwd = Path.cwd().resolve()
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return cwd
    return Path(out).resolve() if out else cwd


def repo_files(root: Path | None = None) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=root or target_root(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [f for f in out.splitlines() if f]


def read_text(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:8192]:
        return None  # binary
    return raw.decode("utf-8", errors="replace")


def locate(f: str, root: Path) -> tuple[str, Path]:
    """Return (report path relative to root, absolute path). Files outside root keep absolute paths."""
    path = Path(f)
    abs_path = path if path.is_absolute() else Path.cwd() / path
    abs_path = Path(os.path.normpath(abs_path))
    try:
        return abs_path.resolve().relative_to(root).as_posix(), abs_path
    except ValueError:
        return abs_path.as_posix(), abs_path


def scan_files(files: list[str], rules, root: Path | None = None) -> list[str]:
    root = (root or target_root()).resolve()
    report = []
    for f in files:
        rel, abs_path = locate(f, root)
        if rel in SKIP_FILES:
            continue
        name = Path(rel).name.lower()
        if (
            name in SENSITIVE_NAMES
            or Path(rel).suffix.lower() in {".p12", ".pfx"}
            or (name == ".env" or name.startswith(".env."))
            and name not in ENV_TEMPLATES
        ):
            report.append(f"{rel}:1: [sensitive-file] credential file must stay local")
            continue
        text = read_text(abs_path)
        if text is None:
            continue
        for n, rule_id, masked in scan_text(text, rules):
            if rule_id == "denylist" and name in LICENSE_NAMES:
                continue  # copyright holder; secret rules still apply
            report.append(f"{rel}:{n}: [{rule_id}] {masked}")
    return report


def main(argv: list[str]) -> int:
    rules = load_rules()
    root = target_root()
    report = scan_files(argv or repo_files(root), rules, root)
    for line in report:
        print(line)
    if report:
        print(
            f"FAIL secret-scan: {len(report)} finding(s). Remove, use a <placeholder>, "
            f"or mark a false positive with '{ALLOW_MARKER}'."
        )
        return 1
    print("PASS secret-scan")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
