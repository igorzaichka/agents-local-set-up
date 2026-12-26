"""touches_check.py lists changed files that a task's `Touches:` entries do not cover; runner_merge.sh prints them.

Run: python -m unittest tests.test_touches_check
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import git_env  # noqa: F401

T = Path(__file__).resolve().parent.parent / "templates" / "factory"
SCRIPT = T / "tools" / "factory" / "touches_check.py"
sys.path.insert(0, str(SCRIPT.parent))
import touches_check  # noqa: E402

BASH, GIT = shutil.which("bash"), shutil.which("git")
TASK = """Task PRJ-7 - Add retry

Description:
--------------------------------------------------
Retry failed sends.
Touches: `src/send.py`, src/retry/, tests/**/test_send*.py

Acceptance Criteria:
--------------------------------------------------
- [ ] #1 retried once
"""


class Matching(unittest.TestCase):
    def test_rule_is_the_one_the_backlog_runner_states(self):
        runner = (T / ".claude" / "agents" / "backlog-runner.md").read_text(encoding="utf-8")
        self.assertIn(touches_check.OVERLAP_RULE, runner)

    def test_covers(self):
        for entry, path, expected in (
            ("src/a.py", "src/a.py", True),
            ("src/a.py", "src/a.pyc", False),
            ("src/a.py", "src/A.py", False),
            ("src", "src/x/a.py", True),
            ("src/", "src/a.py", True),
            ("src", "src2/a.py", False),
            ("src/*.py", "src/a.py", True),
            ("src/*.py", "src/x/a.py", False),
            ("src/*", "src/x/a.py", True),
            ("src/**", "src/x/y/a.py", True),
            ("tests/**/test_a.py", "tests/test_a.py", True),
            ("tests/**/test_a.py", "tests/x/y/test_a.py", True),
            ("**/a.py", "a.py", True),
            ("src/?.py", "src/ab.py", False),
            ("app/[id]/page.tsx", "app/[id]/page.tsx", True),
        ):
            with self.subTest(entry=entry, path=path):
                self.assertEqual(touches_check.covers(entry, path), expected)

    def test_parse(self):
        self.assertEqual(touches_check.parse_task(TASK), ["src/send.py", "src/retry/", "tests/**/test_send*.py"])
        self.assertEqual(
            touches_check.parse_task("**Touches:** a.py,\n  b\\c.py\n\nTouches: ./d\n"), ["a.py", "b/c.py", "d"]
        )
        self.assertEqual(touches_check.parse_task("no list here; the Touches: word mid-line\nTouches:\n"), [])


@unittest.skipUnless(GIT, "git missing")
class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        ident = {
            f"GIT_{who}_{k}": v
            for who in ("AUTHOR", "COMMITTER")
            for k, v in (("NAME", "t"), ("EMAIL", "t@example.com"))
        }
        self.env = {**os.environ, **ident}
        self.git(self.tmp, "init", "-q", "-b", "main", str(self.repo))
        self.write("src/send.py", "x = 1\n")
        self.write("src/other.py", "x = 1\n")
        self.write(".gitignore", ".verify-logs/\n")
        self.commit("init")
        self.git(self.repo, "checkout", "-qb", "feature")

    def write(self, rel, text, root=None):
        p = (root or self.repo) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def git(self, cwd, *args):
        r = subprocess.run([GIT, *args], cwd=cwd, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def commit(self, subject):
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", subject)

    def check(self, *args, stdin=""):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(self.repo), *args],
            input=stdin,
            env=self.env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )


class Cli(Repo):
    def test_change_inside_the_list_and_bookkeeping_is_ok(self):
        self.write("src/send.py", "x = 2\n")
        self.write("src/retry/policy.py", "y = 1\n")
        self.write("tests/test_send_retry.py", "z = 1\n")
        for rel in (".speckit/prj-7/plan.md", "backlog/tasks/prj-7.md", "CHANGELOG.md"):
            self.write(rel, "note\n")
        r = self.check(stdin=TASK)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("outside", r.stdout)

    def test_lists_committed_uncommitted_and_untracked_files_outside(self):
        self.write("committed.py", "a\n")
        self.commit("work")
        self.write("src/other.py", "x = 2\n")
        self.write("neu/ünt.py", "a\n")
        self.write("src/send.py", "x = 2\n")
        r = self.check(stdin=TASK)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(
            r.stdout.splitlines(),
            [f"outside Touches: {p}" for p in ("committed.py", "neu/ünt.py", "src/other.py")],
        )

    def test_rename_out_of_the_list_names_both_paths(self):
        self.git(self.repo, "mv", "src/other.py", "moved.py")
        r = self.check("--touches", "moved.py")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines(), ["outside Touches: src/other.py"])

    def test_later_main_commits_are_not_the_tasks_changes(self):
        self.git(self.repo, "checkout", "-q", "main")
        self.write("theirs.py", "a\n")
        self.commit("other task")
        self.git(self.repo, "checkout", "-q", "feature")
        self.assertEqual(self.check("--touches", "src").returncode, 0)

    def test_explicit_base_and_task_file_from_a_subdirectory(self):
        self.write("committed.py", "a\n")
        self.commit("work")
        task = self.tmp / "task.txt"
        task.write_text("Touches: src\n", encoding="utf-8")
        r = self.check("--task", str(task), "--base", "HEAD", "--repo", str(self.repo / "src"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.check("--task", str(task), "--repo", str(self.repo / "src"))
        self.assertEqual(r.stdout.splitlines(), ["outside Touches: committed.py"], r.stderr)

    def test_missing_list_is_not_a_finding(self):
        self.write("anything.py", "a\n")
        for args, stdin in ((("--touches", " "), ""), ((), "no list\n"), ((), "")):
            with self.subTest(args=args, stdin=stdin):
                r = self.check(*args, stdin=stdin)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("no `Touches:` list", r.stdout)

    def test_bad_input_is_one_line(self):
        for args in (
            ("--touches", "src", "--base", "nope"),
            ("--touches", "src", "--repo", str(self.tmp)),
            ("--task", str(self.tmp / "missing")),
        ):
            with self.subTest(args=args):
                r = self.check(*args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertNotIn("Traceback", r.stderr)


@unittest.skipUnless(BASH and GIT, "bash or git missing")
class RunnerMerge(Repo):
    """runner_merge.sh reports the files outside the task's list and still merges."""

    def test_reports_and_does_not_block(self):
        self.git(self.repo, "checkout", "-q", "main")
        for rel in ("runner_merge.sh", "factory/persist_review.py", "factory/touches_check.py"):
            self.write(f"tools/{rel}", (T / "tools" / rel).read_text(encoding="utf-8"))
        self.write("tools/verify.sh", "exit 0\n")
        self.commit("runner")
        wt = self.tmp / "wt"
        self.git(self.repo, "worktree", "add", "-q", "-b", "prj-7", str(wt))
        slug = "prj-7-add-retry"
        self.write("src/send.py", "x = 2\n", wt)
        self.write("src/other.py", "x = 2\n", wt)
        self.write(f".speckit/{slug}/plan.md", "Slices: S1 (all)\n", wt)
        self.write(f".speckit/{slug}/review.md", "## S1 cycle 1 -- Verdict: approved\n\nVerdict: approved\n", wt)
        backlog, merge = self.tmp / "backlog.sh", self.tmp / "merge.sh"
        backlog.write_text(
            "#!/usr/bin/env bash\n[ \"$*\" = 'task PRJ-7 --plain' ] && echo 'Touches: src/send.py'\n",
            encoding="utf-8",
            newline="\n",
        )
        merge.write_text("#!/usr/bin/env bash\necho merged-stub\n", encoding="utf-8", newline="\n")
        backlog.chmod(0o755)
        merge.chmod(0o755)
        env = {
            **self.env,
            "RUNNER_BACKLOG": backlog.as_posix(),
            "RUNNER_MERGE_WORKTREE_SH": merge.as_posix(),
            "RUNNER_LOGDIR": (self.tmp / "l").as_posix(),
            "PYTHON": sys.executable,
        }
        r = subprocess.run(
            [BASH, "tools/runner_merge.sh", wt.as_posix(), slug, (self.tmp / "m.txt").as_posix()],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("outside Touches: src/other.py", r.stdout)
        self.assertNotIn("outside Touches: src/send.py", r.stdout)
        self.assertIn("merged-stub", r.stdout)


if __name__ == "__main__":
    unittest.main()
