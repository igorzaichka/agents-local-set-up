#!/usr/bin/env python3
"""Tree stamp: proof that `tools/verify.sh all` passed on one exact working-tree content hash.

Usage: tree_stamp.py begin|commit --steps a,b|check|missing [--repo PATH]
`missing` prints the GATE_STEPS (comma list, GATE_ORDER) the stamp does not prove on the current tree; exit 0.
Exit: 0 ok / stamp matches; 1 no stamp written / mismatch (any doubt, never an exception).

Why: the merge gate re-ran steps that `verify.sh all` just passed on the same tree. The stamp lets
tools/merge-worktree.sh tell tools/merge-gate.sh (env MERGE_GATE_MISSING) which GATE_STEPS it may skip when nothing
changed since; any doubt lists every step. Edit GATE_ORDER to the steps your merge gate repeats.
Tree hash = `git write-tree` of a temp index holding every non-ignored file (tracked, staged-only and untracked); the
real index is never touched. `.verify-logs/` is excluded so writing the stamp cannot change the tree.
Existing solutions checked: pre-commit has no tree-result cache; git plumbing + stdlib (subprocess/json/tempfile).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

STAMP_REL = ".verify-logs/tree-stamp.json"
PENDING_REL = ".verify-logs/tree-stamp.pending"
GATE_ORDER = ("test", "crap", "dry")
GATE_STEPS = frozenset(GATE_ORDER)
GIT_TIMEOUT = 60
GIT = shutil.which("git") or "git"
TREE_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")


@dataclass(frozen=True)
class TreeStamp:
    tree: str
    steps: tuple[str, ...]

    def to_json(self) -> str:
        return json.dumps({"tree": self.tree, "steps": list(self.steps)})

    @classmethod
    def parse(cls, raw: str) -> TreeStamp | None:
        """Defensive: anything but `{tree: hex, steps: [str]}` is None."""
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        tree, steps = data.get("tree"), data.get("steps")
        if not isinstance(tree, str) or not TREE_RE.match(tree):
            return None
        if not isinstance(steps, list) or not all(isinstance(s, str) for s in steps):
            return None
        return cls(tree, tuple(steps))


def current_tree(repo: Path) -> str | None:
    """Content hash of the whole working tree (untracked included); None on any git trouble."""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
            base = [GIT, "-C", str(repo)]
            # Not an `:(exclude)` pathspec on add: git refuses it with rc 1 when the named dir is gitignored (it is).
            for cmd in (
                ["add", "-A", "--", "."],
                ["rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", ".verify-logs"],
            ):
                subprocess.run([*base, *cmd], env=env, check=True, capture_output=True, timeout=GIT_TIMEOUT)
            out = subprocess.run(
                [*base, "write-tree"], env=env, check=True, capture_output=True, text=True, timeout=GIT_TIMEOUT
            )
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired):
        return None
    tree = out.stdout.strip()
    return tree if TREE_RE.match(tree) else None


def begin(repo: Path) -> int:
    """Drop any stale stamp, remember the tree at the start of the run."""
    (repo / STAMP_REL).unlink(missing_ok=True)
    pending = repo / PENDING_REL
    pending.unlink(missing_ok=True)
    tree = current_tree(repo)
    if tree is None:
        return 1
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text(tree, encoding="utf-8")
    return 0


def commit(repo: Path, steps: list[str]) -> int:
    """Write the stamp only if the tree equals the one recorded by `begin`."""
    pending = repo / PENDING_REL
    try:
        start = pending.read_text(encoding="utf-8").strip()
    except OSError:
        print("stamp: skipped (no begin)")
        return 1
    pending.unlink(missing_ok=True)
    if start != current_tree(repo):
        print("stamp: skipped (tree changed)")
        return 1
    (repo / STAMP_REL).write_text(TreeStamp(start, tuple(steps)).to_json(), encoding="utf-8")
    return 0


def check(repo: Path, required: frozenset[str] = GATE_STEPS) -> tuple[bool, str]:
    """Stamp proves `required` steps passed on exactly the current tree (default: the merge-gate steps)."""
    try:
        raw = (repo / STAMP_REL).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False, "no stamp"
    stamp = TreeStamp.parse(raw)
    if stamp is None:
        return False, "corrupt stamp"
    if not set(stamp.steps) >= required:
        return False, "stamp lacks gate steps"
    tree = current_tree(repo)
    if tree is None:
        return False, "tree unreadable"
    if tree != stamp.tree:
        return False, "tree changed"
    return True, tree


def missing(repo: Path, required: tuple[str, ...] = GATE_ORDER) -> list[str]:
    """List the `required` steps the stamp does not prove on the current tree (all of them on any doubt)."""
    try:
        stamp = TreeStamp.parse((repo / STAMP_REL).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return list(required)
    if stamp is None or stamp.tree != current_tree(repo):
        return list(required)
    return [s for s in required if s not in stamp.steps]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0] if __doc__ else None)
    ap.add_argument("action", choices=["begin", "commit", "check", "missing"])
    ap.add_argument("--repo", type=Path, default=Path.cwd())
    ap.add_argument("--steps", default="")
    ap.add_argument(
        "--require", default="", help="check: comma list of steps the stamp must cover (default GATE_STEPS)"
    )
    args = ap.parse_args(argv)
    repo: Path = args.repo
    if args.action == "begin":
        return begin(repo)
    if args.action == "commit":
        return commit(repo, [s for s in args.steps.split(",") if s])
    if args.action == "missing":
        print(",".join(missing(repo)))
        return 0
    ok, detail = check(repo, frozenset(s for s in args.require.split(",") if s) or GATE_STEPS)
    print(f"stamp: match {detail}" if ok else f"stamp: mismatch ({detail})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
