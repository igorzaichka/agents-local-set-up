"""Test-first gate: red_evidence.py + dev-stop-verify.sh block a dev run that never saw a red test.

Run: python -m unittest discover -s tests
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import git_env  # noqa: F401

T = Path(__file__).resolve().parent.parent / "templates" / "factory"
SCRIPT = T / "tools" / "factory" / "red_evidence.py"
HOOK = T / ".claude" / "hooks" / "dev-stop-verify.sh"


def result_line(text: str) -> str:
    return json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": text}]}})


def assistant_line(text: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})


class RedEvidence(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_script(self, lines, last="", payload=None):
        tr = self.dir / "agent.jsonl"
        tr.write_text("\n".join(lines) + "\n", encoding="utf-8")
        data = payload if payload is not None else {"agent_transcript_path": str(tr), "last_assistant_message": last}
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT)], input=json.dumps(data), capture_output=True, text=True
        )

    def test_red_run_passes_and_quotes_line(self):
        res = self.run_script(
            [result_line("test-touched -> test\nFAIL test -- Ran 3 tests (log: x)"), result_line("PASS test")]
        )
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), "Red: FAIL test -- Ran 3 tests (log: x)")

    def test_suite_named_test_step_counts(self):
        res = self.run_script([json.dumps({"message": {"content": [{"type": "tool_result", "content": [
            {"type": "text", "text": "FAIL test-server -- 2 failed"}]}]}})])  # fmt: skip
        self.assertEqual(res.returncode, 0)

    def test_green_only_run_fails(self):
        res = self.run_script([result_line("PASS format\nPASS test -- Ran 5 tests")])
        self.assertEqual(res.returncode, 1)

    def test_fail_quoted_in_assistant_text_is_no_evidence(self):
        res = self.run_script([assistant_line("FAIL test -- I expect this"), result_line("PASS test")])
        self.assertEqual(res.returncode, 1)

    def test_other_failing_steps_are_no_evidence(self):
        res = self.run_script([result_line("FAIL build -- error\nFAIL format")])
        self.assertEqual(res.returncode, 1)

    def test_exemption_needs_a_reason(self):
        ok = self.run_script([result_line("PASS test")], last="done\nRed: n/a -- style-only fix cycle")
        self.assertEqual((ok.returncode, ok.stdout.strip()), (0, "Red: n/a -- style-only fix cycle"))
        self.assertEqual(self.run_script([result_line("PASS test")], last="Red: n/a").returncode, 1)
        self.assertEqual(self.run_script([result_line("PASS test")], last="Red: n/a -- ").returncode, 1)

    def test_bad_input_exits_2(self):
        self.assertEqual(self.run_script([], payload={"x": 1}).returncode, 2)
        missing = {"agent_transcript_path": str(self.dir / "nope.jsonl")}
        self.assertEqual(self.run_script([], payload=missing).returncode, 2)


@unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "bash/git missing")
class DevStopHook(unittest.TestCase):
    """The hook in a scratch repo on a feature branch, with a verify.sh stub that passes."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        git = lambda *a: subprocess.run(["git", *a], cwd=self.repo, capture_output=True, check=True)  # noqa: E731
        git("init", "-q", "-b", "feature")
        (self.repo / "tools" / "factory").mkdir(parents=True)
        (self.repo / "tools" / "verify.sh").write_text("#!/usr/bin/env bash\necho 'PASS test'\n", encoding="utf-8")
        shutil.copy(SCRIPT, self.repo / "tools" / "factory" / "red_evidence.py")

    def tearDown(self):
        self._tmp.cleanup()

    def hook(self, lines, last="", active=False):
        tr = self.repo / "agent.jsonl"
        tr.write_text("\n".join(lines) + "\n", encoding="utf-8")
        payload = {
            "stop_hook_active": active,
            "cwd": str(self.repo),
            "agent_transcript_path": str(tr),
            "last_assistant_message": last,
        }
        return subprocess.run(
            [shutil.which("bash"), HOOK.as_posix()],  # Git Bash on Windows, not WSL bash.exe
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            cwd=self.repo,
        )

    def test_blocks_without_red_run(self):
        res = self.hook([result_line("PASS test")])
        self.assertEqual(res.returncode, 2)
        self.assertIn("no red test run", res.stderr)

    def test_allows_with_red_run_or_exemption(self):
        self.assertEqual(self.hook([result_line("FAIL test -- 1 failed"), result_line("PASS test")]).returncode, 0)
        self.assertEqual(self.hook([result_line("PASS test")], last="Red: n/a -- docs only").returncode, 0)

    def test_second_stop_allowed(self):
        self.assertEqual(self.hook([result_line("PASS test")], active=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
