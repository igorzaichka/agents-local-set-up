"""tools/verify.sh of the factory template: right checkout, honest cache keys, one suite at a time, no needless re-runs.

Run: python -m unittest discover -s tests
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import git_env  # noqa: F401

T = Path(__file__).resolve().parent.parent / "templates" / "factory"
BASH, GIT = shutil.which("bash"), shutil.which("git")
RED_RE = re.compile(r"^\s*FAIL (test[\w-]*)\b(?!.*timed out after).*$", re.M)  # tools/factory/red_evidence.py

# The suite appends to runs.log (ignored by git), so a test can count real runs.
SUITE = """\
mkdir -p .verify-logs
echo "$*" >>.verify-logs/runs.log
sleep "${SUITE_SLEEP:-0}"
[ -f .verify-logs/flaky-pass ] && exit 0
if grep -q bad src/a.txt; then echo "FAIL case_a"; exit 1; fi
echo "Ran 1 tests"
"""
SELECT = """\
if [ "${1:-}" = run ]; then shift; exec bash suite.sh "$@"; fi
cat .verify-logs/selection
"""


def filled() -> str:
    script = (T / "tools" / "verify.sh").read_text(encoding="utf-8")
    for k, v in {
        "<SLOT:step-list, e.g. build | test>": "build",
        "<SLOT:error-line-regex, e.g. error|FAILED|Traceback>": "FAIL",
        "<SLOT:test-cmd>": "X=1 && bash suite.sh whole",  # a compound command must work as slot text
        "<SLOT:test-summary-regex>": "^Ran",
        "<SLOT:source-and-test-path-regex>": "^(src|tests)/",
        "pre-commit run --all-files": "true",
        "python3 tools/quality/limits_check.py": "true",
    }.items():
        script = script.replace(k, v)
    return re.sub(r"<SLOT:[^>]*>", "true", script)


@unittest.skipUnless(BASH and GIT, "bash or git missing")
class VerifyRepo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        ident = {
            f"GIT_{who}_{k}": v
            for who in ("AUTHOR", "COMMITTER")
            for k, v in (("NAME", "t"), ("EMAIL", "t@example.com"))
        }
        self.env = {**os.environ, **ident, "PYTHON": sys.executable}
        for name in ("VERIFY_NO_CACHE", "VERIFY_LOCK_WAIT", "TEST_FILES", "QUALITY_UPDATE"):
            self.env.pop(name, None)
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main", ".")
        self.write("tools/verify.sh", filled())
        self.write("tools/factory/tree_stamp.py", (T / "tools/factory/tree_stamp.py").read_text(encoding="utf-8"))
        self.write("suite.sh", SUITE)
        self.write(".gitignore", ".verify-logs/\n.claude/worktrees/\n")
        self.write("src/a.txt", "ok\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "init")
        self.logs = self.repo / ".verify-logs"
        self.logs.mkdir()

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def git(self, *args, cwd=None):
        r = subprocess.run([GIT, *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def verify(self, *args, cwd=None, script="tools/verify.sh", **env):
        return subprocess.run(
            [BASH, script, *args], cwd=cwd or self.repo, env={**self.env, **env}, capture_output=True, text=True
        )

    def runs(self):
        log = self.logs / "runs.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


class SkippedStep(VerifyRepo):
    def test_a_step_without_a_tool_is_not_reported_as_pass(self):
        text = (self.repo / "tools/verify.sh").read_text(encoding="utf-8")
        start = text.index("step_dry() {")
        body = text[start:].replace("    true ", '    echo "SKIP dry: no tool here" ', 1)
        self.write("tools/verify.sh", text[:start] + body)
        for _ in range(2):  # the second call must not turn into "PASS dry (cached)"
            r = self.verify("dry", "limits")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("SKIP dry: no tool here", r.stdout)
            self.assertNotIn("PASS dry", r.stdout)
            self.assertIn("PASS limits", r.stdout)


class RightCheckout(VerifyRepo):
    def test_worktree_script_refuses_another_checkout(self):
        wt = self.repo / ".claude" / "worktrees" / "w"
        self.git("worktree", "add", "-q", "-b", "w", str(wt))
        r = self.verify("test", script=(wt / "tools/verify.sh").as_posix())  # cwd = main
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL wrong tree", r.stdout)
        self.assertEqual(self.runs(), [])
        r = self.verify("test", cwd=wt / "src", script=(wt / "tools/verify.sh").as_posix())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_git_env_does_not_leak_into_steps(self):
        self.write("suite.sh", SUITE + '[ -z "${GIT_DIR:-}${GIT_WORK_TREE:-}${GIT_INDEX_FILE:-}" ] || exit 1\n')
        r = self.verify("test", GIT_DIR=str(self.repo / ".git"), GIT_WORK_TREE=str(self.repo))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class CacheKeys(VerifyRepo):
    def test_same_size_edit_is_never_a_cached_pass(self):
        # An edit of the same size within the timestamp granularity: git re-reads the file only because the index is
        # not newer than it. A copy of the index with a fresh mtime loses that, and the old hash comes back.
        self.git("config", "core.trustctime", "false")
        f, index, when = self.repo / "src/a.txt", self.repo / ".git" / "index", time.time() - 100
        os.utime(f, (when, when))
        self.git("add", "-A")
        os.utime(index, (when, when))
        self.assertEqual(self.verify("test").returncode, 0)
        self.write("src/a.txt", "no\n")
        os.utime(f, (when, when))
        os.utime(index, (when, when))
        self.assertNotIn("(cached)", self.verify("test").stdout)

    def test_runner_edit_invalidates_scoped_pass(self):
        self.assertIn("PASS build", self.verify("build").stdout)
        self.assertIn("(cached)", self.verify("build").stdout)
        self.write("tools/verify.sh", filled() + "# edited\n")
        self.assertNotIn("(cached)", self.verify("build").stdout)

    def test_no_temp_index_left_behind(self):
        self.verify("test")
        self.assertEqual(list(self.logs.glob(".cache-index*")), [])


class FailMemo(VerifyRepo):
    def setUp(self):
        super().setUp()
        self.write("src/a.txt", "bad\n")

    def test_same_tree_replays_the_fail_and_its_lines(self):
        first, second = self.verify("test"), self.verify("test")
        self.assertEqual((first.returncode, second.returncode), (1, 1))
        self.assertEqual(len(self.runs()), 1)
        self.assertIn("cached FAIL", second.stdout)
        self.assertIn("FAIL case_a", second.stdout)
        self.assertRegex(second.stdout, RED_RE)

    def test_any_edit_runs_again(self):
        self.verify("test")
        self.write("other.txt", "outside every scope\n")
        self.verify("test")
        self.assertEqual(len(self.runs()), 2)
        self.write("src/a.txt", "ok\n")
        self.assertEqual(self.verify("test").returncode, 0)

    def test_one_fresh_rerun_then_replay(self):
        self.verify("test")
        self.assertNotIn("cached FAIL", self.verify("--no-cache", "test").stdout)
        self.assertEqual(len(self.runs()), 2)
        third = self.verify("--no-cache", "test")
        self.assertEqual(third.returncode, 1)
        self.assertIn("cached FAIL", third.stdout)
        self.assertEqual(len(self.runs()), 2)

    def test_flake_that_passes_clears_the_memo(self):
        self.verify("test")
        (self.logs / "flaky-pass").touch()
        self.assertEqual(self.verify("--no-cache", "test").returncode, 0)
        self.assertIn("PASS test", self.verify("test").stdout)
        self.assertEqual(list((self.logs / "cache").glob("test.*")), [])

    def test_memo_expires(self):  # a cause outside the tree (service was down) must not stay red for ever
        self.verify("test")
        self.verify("--no-cache", "test")
        old = time.time() - 2 * 3600
        os.utime(self.logs / "cache" / "test.fail", (old, old))
        (self.logs / "flaky-pass").touch()
        self.assertEqual(self.verify("test").returncode, 0)

    def test_replay_never_reaches_the_stamp(self):
        self.verify("all")
        self.verify("all")
        self.assertFalse((self.logs / "tree-stamp.json").exists())


class SeveralSteps(VerifyRepo):
    def test_later_pass_does_not_hide_an_earlier_fail(self):
        self.write("src/a.txt", "bad\n")
        self.assertEqual(self.verify("test", "build").returncode, 1)
        timing = (self.logs / "timing.log").read_text(encoding="utf-8")
        self.assertRegex(timing, r" test \d+s FAIL")
        self.assertRegex(timing, r" build \d+s PASS")


class StepLock(VerifyRepo):
    def lock(self, pid):
        d = self.logs / "test.lock"
        d.mkdir()
        (d / "pid").write_text(f"{pid}\n", encoding="utf-8")

    def test_dead_owner_is_taken_over(self):
        dead = subprocess.run([BASH, "-c", "echo $$"], capture_output=True, text=True).stdout.strip()
        self.lock(dead)
        self.assertEqual(self.verify("test", VERIFY_LOCK_WAIT="0").returncode, 0)
        self.assertFalse((self.logs / "test.lock").exists())

    def test_busy_is_red_but_no_test_evidence(self):
        holder = subprocess.Popen(
            [BASH, "-c", "echo $$; read -r _"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        try:
            self.lock(holder.stdout.readline().strip())
            r = self.verify("test", VERIFY_LOCK_WAIT="0")
        finally:
            holder.communicate("\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("BUSY test", r.stdout)
        self.assertNotRegex(r.stdout, RED_RE)
        self.assertEqual(self.runs(), [])
        self.assertTrue((self.logs / "test.lock").exists())  # not ours to remove

    def test_second_run_waits_and_reuses_the_result(self):
        for text, rc in (("ok\n", 0), ("bad\n", 1)):
            with self.subTest(rc=rc):
                self.write("src/a.txt", text)
                before = len(self.runs())
                env = {**self.env, "SUITE_SLEEP": "4"}
                first = subprocess.Popen(
                    [BASH, "tools/verify.sh", "test"], cwd=self.repo, env=env, stdout=subprocess.PIPE
                )
                deadline = time.time() + 30
                while not (self.logs / "test.lock" / "pid").exists() and time.time() < deadline:
                    time.sleep(0.05)
                second = self.verify("test")
                first.communicate()
                self.assertEqual((first.returncode, second.returncode), (rc, rc), second.stdout)
                self.assertIn("WAIT test", second.stdout)
                self.assertIn("cached", second.stdout)
                self.assertEqual(len(self.runs()), before + 1)


class SuiteTimeout(VerifyRepo):
    def test_missing_test_command_is_no_red_evidence(self):
        self.write("tools/verify.sh", filled().replace("bash suite.sh whole", "no-such-runner"))
        r = self.verify("test")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ERROR test", r.stdout)
        self.assertNotRegex(r.stdout, RED_RE)

    def test_hung_suite_is_killed(self):
        t0 = time.time()
        r = self.verify("test", SUITE_SLEEP="60", VERIFY_TEST_TIMEOUT="2")
        self.assertEqual(r.returncode, 1)
        self.assertIn("timed out after 2s", r.stdout)
        self.assertLess(time.time() - t0, 40)
        self.assertFalse((self.logs / "test.lock").exists())


class TestSelection(VerifyRepo):
    def setUp(self):
        super().setUp()
        self.git("switch", "-qc", "feature")
        self.write("src/a.txt", "changed\n")

    def select(self, text):
        self.write("tools/factory/test_select.sh", SELECT)
        self.write("tests/t1", "")
        self.write("tests/t2", "")
        (self.logs / "selection").write_text(text, encoding="utf-8", newline="\n")

    def test_without_a_selector_touched_runs_the_suite(self):
        self.assertEqual(self.verify("test-touched").returncode, 0)
        self.assertEqual(self.runs(), ["whole"])

    def test_selected_files_only(self):
        self.select("# nearest 2 of 9 affected\ntests/t1\r\ntests/t2\n")
        r = self.verify("test-touched")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nearest 2 of 9", r.stdout)
        self.assertEqual(self.runs(), ["tests/t1 tests/t2"])

    def test_red_selection_counts_as_red_test(self):
        self.select("tests/t1\n")
        self.write("src/a.txt", "bad\n")
        self.assertRegex(self.verify("test-touched").stdout, RED_RE)

    def test_full_and_empty(self):
        self.select("FULL lockfile changed\n")
        self.assertIn("lockfile changed", self.verify("test-touched").stdout)
        self.assertEqual(self.runs(), ["whole"])
        self.select("")
        self.assertEqual(self.verify("test-touched").returncode, 0)
        self.assertEqual(self.runs(), ["whole"])

    def test_other_selection_is_another_cache_key(self):
        self.select("tests/t1\n")
        self.verify("test-touched")
        self.assertIn("(cached)", self.verify("test-touched").stdout)
        self.select("tests/t2\n")
        self.verify("test-touched")
        self.assertEqual(self.runs(), ["tests/t1", "tests/t2"])

    def test_selected_pass_never_stands_for_the_suite(self):
        self.select("tests/t1\n")
        self.verify("test-touched")
        self.assertNotIn("(cached)", self.verify("test").stdout)
        self.assertEqual(self.runs(), ["tests/t1", "whole"])
        self.verify("all", "test-touched")
        stamp = json.loads((self.logs / "tree-stamp.json").read_text(encoding="utf-8"))
        self.assertNotIn("test-selected", stamp["steps"])

    def test_named_files(self):
        self.select("tests/t1\n")
        self.assertEqual(self.verify("test-touched", TEST_FILES="tests/t2").returncode, 0)
        self.assertEqual(self.runs(), ["tests/t2"])
        for bad in ("  ", "tests/gone"):
            with self.subTest(files=bad):
                r = self.verify("test-touched", TEST_FILES=bad)
                self.assertEqual(r.returncode, 1)
                self.assertNotRegex(r.stdout, RED_RE)  # nothing ran, so nothing was red
        self.assertEqual(self.runs(), ["tests/t2"])

    def test_named_files_without_a_selector_run_the_whole_suite(self):
        self.write("tests/t1", "x\n")
        self.write("src/a.txt", "bad\n")
        r = self.verify("test-touched", TEST_FILES="tests/t1")
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stdout, RED_RE)
        self.assertEqual(self.runs(), ["whole"])

    def test_broken_selector_is_red_but_no_test_evidence(self):
        self.write("tools/factory/test_select.sh", "echo tests/t1; exit 3\n")
        r = self.verify("test-touched")
        self.assertEqual(r.returncode, 1)
        self.assertNotRegex(r.stdout, RED_RE)
        self.assertEqual(self.runs(), [])


class StopHook(VerifyRepo):
    """dev-stop-verify.sh against the real runner."""

    def test_busy_suite_blocks_the_stop_without_blaming_the_tests(self):
        self.git("switch", "-qc", "feature")
        self.write("src/a.txt", "changed\n")
        holder = subprocess.Popen(
            [BASH, "-c", "echo $$; read -r _"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        try:
            (self.logs / "test.lock").mkdir()
            (self.logs / "test.lock" / "pid").write_text(holder.stdout.readline(), encoding="utf-8")
            r = subprocess.run(
                [BASH, (T / ".claude/hooks/dev-stop-verify.sh").as_posix()],
                input=json.dumps({"stop_hook_active": False, "cwd": self.repo.as_posix()}),
                cwd=self.repo,
                env={**self.env, "VERIFY_LOCK_WAIT": "0"},
                capture_output=True,
                text=True,
            )
        finally:
            holder.communicate("\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["decision"], "block")
        self.assertIn("still running", out["reason"])
        self.assertNotIn("FAILED", out["reason"])

    def test_wait_leaves_room_in_the_hook_timeout(self):
        hook = (T / ".claude/hooks/dev-stop-verify.sh").read_text(encoding="utf-8")
        wait = int(re.search(r"VERIFY_LOCK_WAIT:-(\d+)", hook).group(1))
        self.assertLessEqual(wait, 300)  # the hook itself is cut off after 600 s


if __name__ == "__main__":
    unittest.main()
