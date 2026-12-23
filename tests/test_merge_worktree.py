"""Factory merge scripts and the dev Stop hook recipe: a change cannot merge its own edits to the gate
unattended, and proving a red test never touches the stash shared by all worktrees.

Run: python -m unittest discover -s tests
"""

import os
import re
import shutil
import subprocess
import sys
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


FIXER = """#!/usr/bin/env bash
# Like pre-commit's fixers: rewrites staged files, then fails that commit.
rc=0
for f in $(git diff --cached --name-only --diff-filter=d); do
  if grep -q ' $' "$f"; then sed -i 's/ *$//' "$f"; rc=1; fi
done
exit $rc
"""


class CommitHooks(Repo):
    """A commit hook that rewrites files or fails must not kill the merge half-way or leave main dirty."""

    def hook(self, text):
        p = self.repo / ".git" / "hooks" / "pre-commit"
        p.parent.mkdir(exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        p.chmod(0o755)

    def assert_main_clean(self):
        self.assertEqual(self.main_subject(), "init")
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_fixer_gets_one_retry(self):
        for committed in (False, True):  # True = the runner's `commit --no-verify -m wip`
            with self.subTest(committed=committed):
                self.hook(FIXER)
                self.write(self.wt, "src/app.py", "x = 2   \n")
                if committed:
                    self.git(self.wt, "add", "-A")
                    self.git(self.wt, "commit", "-q", "--no-verify", "-m", "wip")
                r = self.merge()
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual((self.repo / "src/app.py").read_text(encoding="utf-8"), "x = 2\n")
                self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")
                self.git(self.repo, "reset", "-q", "--hard", "HEAD~1")
                self.git(self.repo, "worktree", "add", "-q", "-b", "feature", str(self.wt))

    def test_gate_sees_the_fixed_tree(self):
        self.write(self.repo, "tools/merge-gate.sh", "! grep -q ' $' src/app.py\n")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "gate")
        self.git(self.wt, "merge", "-q", "main")
        self.hook(FIXER)
        self.write(self.wt, "src/app.py", "x = 2   \n")
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-q", "--no-verify", "-m", "wip")
        r = self.merge()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_red_hook_refuses_in_the_worktree_and_keeps_its_history(self):
        self.write(self.wt, "src/app.py", "x = 2\n")
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-qm", "step one")
        self.hook("#!/usr/bin/env bash\necho 'lint: bad'; exit 1\n")
        r = self.merge()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("lint: bad", r.stdout + r.stderr)
        self.assert_main_clean()
        self.assertEqual(self.git(self.wt, "log", "-1", "--format=%s").strip(), "step one")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")

    def test_failed_main_commit_restores_main(self):
        # Passes in the worktree, rewrites a file and fails on main.
        self.hook(
            "#!/usr/bin/env bash\n"
            '[ "$(git branch --show-current)" = main ] || exit 0\n'
            "echo hooked >>src/app.py; exit 1\n"
        )
        self.write(self.wt, "src/app.py", "x = 2\n")
        self.write(self.wt, "src/new.py", "y = 1\n")
        r = self.merge()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assert_main_clean()
        self.assertFalse((self.repo / "src/new.py").exists())
        self.assertTrue(self.wt.exists())
        # What the hook (or a person, meanwhile) wrote on main is kept as a patch, not lost.
        patch = Path(re.search(r"saved: (.+\.patch)", r.stdout).group(1).strip())
        self.assertIn("+hooked", patch.read_text(encoding="utf-8"))

    def test_staged_work_on_main_is_saved_too(self):
        self.hook(
            "#!/usr/bin/env bash\n"
            '[ "$(git branch --show-current)" = main ] || exit 0\n'
            "echo staged >>src/app.py; echo mine >mine.txt; git add src/app.py mine.txt; exit 1\n"
        )
        self.write(self.wt, "src/b.py", "b = 2\n")
        r = self.merge()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        patch = Path(re.search(r"saved: (.+\.patch)", r.stdout).group(1).strip()).read_text(encoding="utf-8")
        for part in ("+staged", "+mine"):
            self.assertIn(part, patch)
        self.assertNotIn("b = 2", patch)  # only what the squash does not hold
        self.assert_main_clean()

    def test_squash_that_stops_half_way_is_undone(self):
        # Stands for a locked file on Windows: git has written part of the squash, then fails.
        real = Path(GIT).as_posix()
        shim = self.tmp / "bin" / "git"
        self.write(
            self.tmp,
            "bin/git",
            "#!/usr/bin/env bash\n"
            'if [ "$1 $2" = "merge --squash" ]; then\n'
            f'  "{real}" show "$3:src/new.py" >src/new.py; echo half >>src/app.py; exit 1\n'
            "fi\n"
            f'exec "{real}" "$@"\n',
        )
        shim.chmod(0o755)
        self.write(self.wt, "src/new.py", "y = 1\n")
        r = self.merge(PATH=f"{shim.parent}{os.pathsep}{self.env['PATH']}")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assert_main_clean()
        self.assertFalse((self.repo / "src/new.py").exists())
        self.assertTrue(self.wt.exists())

    def test_main_edited_while_the_gate_runs_is_not_touched(self):
        for rel, rc in (("src/app.py", 3), ("notes.txt", 3)):
            with self.subTest(file=rel):
                target = (self.repo / rel).as_posix()
                self.write(self.repo, "tools/merge-gate.sh", f"echo mine >> '{target}'\n")
                self.git(self.repo, "add", "tools")
                self.git(self.repo, "commit", "-qm", "gate")
                self.git(self.wt, "merge", "-q", "main")
                self.write(self.wt, "src/b.py", f"b = '{rel}'\n")
                r = self.merge()
                self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
                self.assertIn("mine", (self.repo / rel).read_text(encoding="utf-8"))
                self.assertFalse((self.repo / "src/b.py").exists())
                self.git(self.repo, "checkout", "-q", "--", "src")

    def test_ignored_file_on_main_is_not_overwritten(self):
        self.write(self.repo, ".verify-logs/keep.txt", "mine\n")
        self.write(self.wt, ".verify-logs/keep.txt", "theirs\n")
        self.git(self.wt, "add", "-f", ".verify-logs/keep.txt")
        r = self.merge()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertEqual((self.repo / ".verify-logs/keep.txt").read_text(encoding="utf-8"), "mine\n")


class RunnerSliceCount(Repo):
    """runner_merge.sh counts the slices of the `Slices:` lines, not every S<n> in the plan."""

    def setUp(self):
        super().setUp()
        for rel in ("tools/runner_merge.sh", "tools/factory/persist_review.py", "tools/factory/changelog_normalize.py"):
            self.write(self.repo, rel, (T / rel).read_text(encoding="utf-8"))
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "runner")
        self.git(self.wt, "merge", "-q", "main")
        self.stub = self.tmp / "merge.sh"
        self.stub.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8", newline="\n")
        self.stub.chmod(0o755)

    def run_with(self, plan, reviewed):
        self.write(self.wt, ".speckit/t1/plan.md", plan)
        self.write(
            self.wt,
            ".speckit/t1/review.md",
            "".join(f"## {s} cycle 1 -- Verdict: {v}\n\nVerdict: {v}\n\n" for s, v in reviewed),
        )
        env = {
            **self.env,
            "RUNNER_MERGE_WORKTREE_SH": self.stub.as_posix(),
            "RUNNER_LOGDIR": (self.tmp / "l").as_posix(),
            "PYTHON": sys.executable,
        }
        return subprocess.run(
            [BASH, "tools/runner_merge.sh", self.wt.as_posix(), "t1", self.msg.as_posix()],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
        )

    def test_counts(self):
        ok = "approved"
        design = "\n## Design\n- files go to S3; covers story S15\n"
        for name, plan, reviewed, rc in (
            ("other S<n> ignored", "Slices: S1 (all) -- B1-B8\n" + design, [("S1", ok)], 0),
            ("one line", "Slices: S1: a -- B1 ; S2: b -- B2\n", [("S1", ok), ("S2", ok)], 0),
            ("missing review", "Slices: S1: a -- B1 ; S2: b -- B2\n", [("S1", ok)], 2),
            ("one per line", "**Slices:**\n- S1: a -- B1\n- S2: b -- B2\n" + design, [("S1", ok)], 2),
            ("slice added after the plan", "Slices: S1 (all)\n", [("S1", ok), ("S2", "changes-requested")], 2),
            ("no Slices line", "Complexity: small\n" + design, [("S1", ok)], 2),
            ("commas", "Slices: S1: a, S2: b\n", [("S1", ok)], 2),
            ("bare list", "Slices: S1, S2, S3\n", [("S1", ok), ("S2", ok)], 2),
            ("range", "Slices: S1..S3\n", [("S1", ok), ("S2", ok)], 2),
            ("dash range", "Slices: S1-S3\n", [("S1", ok), ("S2", ok)], 2),
            ("pipes", "Slices: S1: a | S2: b\n", [("S1", ok)], 2),
            ("wrapped line", "Slices:\n- S1: a long scope\n  that wraps\n- S2: b\n", [("S1", ok)], 2),
            ("blank line, numbered list", "Slices:\n\n1. S1: a\n2. S2: b\n\nSee S9.\n", [("S1", ok), ("S2", ok)], 0),
            ("next key ends the block", "Slices: S1 (all)\nApproach: S3: storage\n", [("S1", ok)], 0),
            ("S3 is no slice", "Slices: S1: upload to S3 -- B1\n", [("S1", ok)], 0),
        ):
            with self.subTest(name):
                r = self.run_with(plan, reviewed)
                self.assertEqual(r.returncode, rc, r.stdout + r.stderr)

    def test_red_gate_after_the_approval_is_not_merged(self):
        # The full gate runs after the last review, so "approved" alone proves nothing about it.
        self.write(self.repo, "tools/verify.sh", "exit 1\n")
        self.git(self.repo, "commit", "-qam", "red gate")
        self.git(self.wt, "merge", "-q", "main")
        r = self.run_with("Slices: S1 (all)\n", [("S1", "approved")])
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertEqual(self.main_subject(), "red gate")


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
