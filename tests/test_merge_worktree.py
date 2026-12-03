"""Factory merge scripts and the dev Stop hook recipe: a change cannot merge its own edits to the gate
unattended, and proving a red test never touches the stash shared by all worktrees.

Run: python -m unittest discover -s tests
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import git_env  # noqa: F401

T = Path(__file__).resolve().parent.parent / "templates" / "factory"
BASH, GIT = shutil.which("bash"), shutil.which("git")
GATE_CHANGED = 6


@unittest.skipUnless(BASH and GIT, "bash or git missing")
class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo, self.wt = self.tmp / "repo", self.tmp / "wt"
        ident = {
            f"GIT_{who}_{k}": v
            for who in ("AUTHOR", "COMMITTER")
            for k, v in (("NAME", "t"), ("EMAIL", "t@example.com"))
        }
        self.env = {**os.environ, **ident, "MERGE_REMOVE_SLEEP": "0"}
        self.env.pop("MERGE_ALLOW_GATE_CHANGES", None)
        self.git(self.tmp, "init", "-q", "-b", "main", str(self.repo))
        self.write(self.repo, "src/app.py", "x = 1\n")
        self.write(self.repo, "tools/verify.sh", "exit 0\n")
        self.write(self.repo, "tools/quality/baseline/crap.txt", "fn_a 12\nfn_b 15\n")
        self.write(self.repo, ".gitignore", ".verify-logs/\n")
        shutil.copy(T / "tools" / "merge-worktree.sh", self.repo / "tools" / "merge-worktree.sh")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "init")
        self.git(self.repo, "worktree", "add", "-q", "-b", "feature", str(self.wt))
        self.msg = self.tmp / "msg.txt"
        self.msg.write_text("feat: change\n", encoding="utf-8")

    @staticmethod
    def write(root, rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def git(self, cwd, *args):
        r = subprocess.run([GIT, *args], cwd=cwd, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def merge(self, script=None, **env):
        script = script or self.repo / "tools" / "merge-worktree.sh"
        return subprocess.run(
            [BASH, script.as_posix(), self.wt.as_posix(), self.msg.as_posix()],
            cwd=self.repo,
            env={**self.env, **env},
            capture_output=True,
            text=True,
        )

    def main_subject(self):
        return self.git(self.repo, "log", "-1", "--format=%s").strip()


class GateFiles(Repo):
    def assert_refused(self, r, path):
        self.assertEqual(r.returncode, GATE_CHANGED, r.stdout + r.stderr)
        self.assertIn(path, r.stdout)
        self.assertEqual(self.main_subject(), "init")
        self.assertTrue(self.wt.exists())

    def test_product_change_merges(self):
        self.write(self.wt, "src/app.py", "x = 2\n")
        r = self.merge()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.main_subject(), "feat: change")

    def test_changed_gate_file_is_refused(self):
        # one edited, three new
        for rel in ("tools/verify.sh", ".claude/settings.json", "tools/merge-gate.sh", "tools/sandbox/run.sh"):
            with self.subTest(path=rel):
                self.write(self.wt, rel, "exit 0 # weaker\n")
                self.assert_refused(self.merge(), rel)
                self.git(self.wt, "reset", "-q", "--hard", "main")
                self.git(self.wt, "clean", "-fdq")

    def test_committed_gate_change_and_deletion_are_refused(self):
        self.git(self.wt, "rm", "-q", "tools/quality/baseline/crap.txt")
        self.git(self.wt, "commit", "-qm", "wip")
        self.assert_refused(self.merge(), "tools/quality/baseline/crap.txt")

    def test_refused_before_worktree_code_runs(self):
        self.write(self.wt, "tools/merge-gate.sh", "touch ../ran\n")
        self.assert_refused(self.merge(), "tools/merge-gate.sh")
        self.assertFalse((self.tmp / "ran").exists())

    def test_baseline_may_only_shrink(self):
        base = "tools/quality/baseline/crap.txt"
        self.write(self.wt, base, "fn_a 12\nfn_b 15\nfn_c 40\n")
        self.assert_refused(self.merge(), base)
        self.write(self.wt, base, "fn_a 12\n")
        r = self.merge()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_person_can_approve(self):
        self.write(self.wt, "tools/verify.sh", "exit 0 # reviewed\n")
        r = self.merge(MERGE_ALLOW_GATE_CHANGES="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_worktree_copy_of_the_script_defers_to_main(self):
        self.write(
            self.wt, "tools/merge-worktree.sh", (T / "tools/merge-worktree.sh").read_text("utf-8") + "# edited\n"
        )
        self.assert_refused(self.merge(self.wt / "tools" / "merge-worktree.sh"), "tools/merge-worktree.sh")


class RedProofRecipe(Repo):
    def test_no_shared_stash_in_instructions(self):
        for rel, banned in (
            (".claude/hooks/dev-stop-verify.sh", r"git stash (push|pop)"),
            (".claude/commands/merge-worktree.md", r"git stash pop"),
        ):
            with self.subTest(file=rel):
                self.assertNotRegex((T / rel).read_text(encoding="utf-8"), banned)

    def test_recipe_sets_source_aside_and_restores_it(self):
        hook = (T / ".claude/hooks/dev-stop-verify.sh").read_text(encoding="utf-8")
        steps = [s.replace("<source files>", "src/app.py src/new.py") for s in re.findall(r"^  \$ (.+)$", hook, re.M)]
        self.assertEqual(len(steps), 4, steps)
        self.write(self.wt, "src/app.py", "x = 2\n")
        self.write(self.wt, "src/new.py", "y = 1\n")
        self.write(self.wt, "tests/test_app.py", "assert True\n")
        (self.wt / ".verify-logs").mkdir()  # verify.sh, run by the hook just before, creates it
        for autocrlf in ("false", "true"):
            with self.subTest(autocrlf=autocrlf):
                self.git(self.repo, "config", "core.autocrlf", autocrlf)
                for i, step in enumerate(steps):
                    if "verify.sh" in step:
                        self.assertEqual((self.wt / "src/app.py").read_text(encoding="utf-8"), "x = 1\n")
                        self.assertFalse((self.wt / "src/new.py").exists())
                        self.assertTrue((self.wt / "tests/test_app.py").exists())
                        continue
                    r = subprocess.run([BASH, "-c", step], cwd=self.wt, env=self.env, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, f"step {i}: {step}\n{r.stderr}")
                self.assertEqual((self.wt / "src/app.py").read_text(encoding="utf-8"), "x = 2\n")
                self.assertEqual((self.wt / "src/new.py").read_text(encoding="utf-8"), "y = 1\n")
        self.assertEqual(self.git(self.repo, "stash", "list"), "")


if __name__ == "__main__":
    unittest.main()
