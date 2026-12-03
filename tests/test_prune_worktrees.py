"""prune-worktrees.sh: removes only clean, fully-merged agent worktrees; lists the rest.

Run: python -m unittest discover -s tests
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import git_env  # noqa: F401

# Hooks (pre-commit) export GIT_DIR/GIT_INDEX_FILE; they would redirect git in the temp repo.
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
SCRIPT = Path(__file__).resolve().parent.parent / "templates" / "factory" / "tools" / "prune-worktrees.sh"


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=ENV
    ).stdout.strip()


class PruneWorktrees(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        (self.repo / ".gitignore").write_text(".claude/\nbuild/\n")
        (self.repo / "a.txt").write_text("a\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "init")
        self.wts = self.repo / ".claude" / "worktrees"

    def tearDown(self):
        subprocess.run(["git", "-C", str(self.repo), "worktree", "prune"], capture_output=True, env=ENV)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def wt(self, name, commit=None):
        path = self.wts / name
        git(self.repo, "worktree", "add", "-q", "-b", f"worktree-{name}", str(path))
        if commit:
            (path / commit).write_text(commit + "\n")
            git(path, "add", "-A")
            git(path, "commit", "-qm", commit)
        return path

    def run_script(self, *args):
        env_args = [shutil.which("bash") or "bash", SCRIPT.as_posix(), self.repo.as_posix(), *args]
        r = subprocess.run(env_args, capture_output=True, text=True, env={**ENV, "PRUNE_REMOVE_SLEEP": "0"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_classification_and_apply(self):
        empty = self.wt("empty")
        (empty / "build").mkdir()
        (empty / "build" / "x.o").write_text("ignored\n")  # ignored files do not block removal
        dirty = self.wt("dirty")
        (dirty / "a.txt").write_text("changed\n")
        ahead = self.wt("ahead", commit="ahead.txt")
        squashed = self.wt("squashed", commit="sq.txt")
        git(self.repo, "merge", "--squash", "worktree-squashed")
        git(self.repo, "commit", "-qm", "squash")
        locked = self.wt("locked")
        git(self.repo, "worktree", "lock", str(locked))
        (self.wts / "orphan-empty").mkdir()
        (self.wts / "orphan-full").mkdir()
        (self.wts / "orphan-full" / "f").write_text("x")
        git(self.repo, "branch", "merged-branch")
        git(self.repo, "branch", "unmerged-branch", "worktree-ahead")

        out = self.run_script()
        for want in ("REMOVE", "empty"), ("REMOVE", "squashed"), ("RMDIR", "orphan-empty"), ("DELETE", "merged-branch"):
            self.assertTrue(any(ln.startswith(want[0]) and want[1] in ln for ln in out.splitlines()), (want, out))
        for name in "dirty", "ahead", "locked", "orphan-full", "unmerged-branch":
            self.assertTrue(any(ln.startswith("HUMAN") and name in ln for ln in out.splitlines()), (name, out))
        self.assertTrue(empty.exists(), "dry-run must not touch disk")

        self.run_script("--apply")
        for p in empty, squashed, self.wts / "orphan-empty":
            self.assertFalse(p.exists(), p)
        for p in dirty, ahead, locked, self.wts / "orphan-full":
            self.assertTrue(p.exists(), p)
        branches = git(self.repo, "branch", "--format=%(refname:short)").split()
        self.assertNotIn("worktree-empty", branches)
        self.assertNotIn("worktree-squashed", branches)
        self.assertNotIn("merged-branch", branches)
        self.assertIn("worktree-ahead", branches)
        self.assertIn("unmerged-branch", branches)

        again = self.run_script()
        self.assertIn("remove=0 branches=0", again)

    def test_min_age_keeps_fresh_worktrees(self):
        fresh = self.wt("fresh")
        (self.wts / "orphan-fresh").mkdir()
        out = self.run_script("--apply", "--min-age-hours", "1")
        self.assertIn("remove=0 branches=0", out)
        self.assertEqual(sum(ln.startswith("YOUNG") for ln in out.splitlines()), 2, out)
        self.assertTrue(fresh.exists())
        self.assertIn("worktree-fresh", git(self.repo, "branch", "--format=%(refname:short)").split())


if __name__ == "__main__":
    unittest.main()
