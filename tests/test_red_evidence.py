"""Test-first gate: red_evidence.py + dev-stop-verify.sh block a dev run that never saw a red test.

Run: python -m unittest discover -s tests
"""

import json
import os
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

    def test_message_outside_the_console_code_page(self):  # Windows Python decodes piped stdin as cp1252 by default
        for text in ("Red: n/a \u2014 \u201cdocs\u201d", "Red: n/a -- \u201cdocs\u201d \u2192 only"):
            with self.subTest(text=text):
                data = {"agent_transcript_path": str(self.dir / "agent.jsonl"), "last_assistant_message": text}
                (self.dir / "agent.jsonl").write_text(result_line("PASS test") + "\n", encoding="utf-8")
                res = subprocess.run(
                    [sys.executable, "-I", str(SCRIPT)],
                    input=json.dumps(data, ensure_ascii=False).encode(),
                    capture_output=True,
                )
                self.assertEqual(res.returncode, 0 if " -- " in text else 1, res.stderr)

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

    def hook(self, lines, last="", active=False, cwd=None, **env):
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
            input=json.dumps(payload, ensure_ascii=False),  # as Claude Code sends it: raw UTF-8
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=cwd or self.repo,
            env={**{k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}, **env},
        )

    def verify_prints(self, text):
        body = f"#!/usr/bin/env bash\ncat <<'EOF'\n{text}\nEOF\nexit 1\n"
        (self.repo / "tools" / "verify.sh").write_bytes(body.encode() if isinstance(body, str) else body)

    def reason(self, res):
        """The block reason Claude Code reads: one JSON object on stdout, nothing else, exit 0."""
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual((sorted(out), out["decision"]), (["decision", "reason"], "block"))
        return out["reason"]

    def test_blocks_without_red_run(self):
        reason = self.reason(self.hook([result_line("PASS test")]))
        self.assertIn("no red test run", reason)
        self.assertIn("  $ git apply -R .verify-logs/red.patch\n", reason)

    def test_failing_tests_block_whatever_they_print(self):
        # Exit 2 with blank stdout and one of these on stderr counts as a missing hook script: dev would stop red.
        for text in (
            "FAIL test -- cat: x.txt: No such file or directory",
            "FAIL test -- bash: can't open file",
            'FAIL test -- "quoted" \\ back\\slash \t tab\r\nline two \u2192 \u201cx\u201d',
        ):
            with self.subTest(text=text):
                self.verify_prints(text)
                reason = self.reason(self.hook([]))
                self.assertIn("test-touched FAILED", reason)
                self.assertIn(text.replace("\r\n", "\n"), reason)

    def test_output_that_is_not_utf8_still_blocks(self):
        (self.repo / "tools" / "verify.sh").write_bytes(b"printf 'FAIL test \\377\\376 x\\n'; exit 1\n")
        self.assertIn("FAIL test \ufffd\ufffd x", self.reason(self.hook([])))

    def test_blocks_from_another_directory(self):  # hook cwd, project and worktree are three places
        other = self.repo / "elsewhere"
        other.mkdir()
        self.verify_prints("FAIL test -- x")
        for project in (self.repo, other):
            with self.subTest(project=project.name):
                self.assertIn("FAILED", self.reason(self.hook([], cwd=other, CLAUDE_PROJECT_DIR=str(project))))

    def test_blocks_with_exit_2_when_python_cannot_encode(self):
        py = self.repo / ".venv" / "bin" / "python"
        py.parent.mkdir(parents=True)
        real = Path(sys.executable).as_posix()
        py.write_text(
            f'#!/usr/bin/env bash\ncase "$*" in *stop_hook_active*) exec "{real}" "$@" ;; esac\nexit 1\n',
            encoding="utf-8",
            newline="\n",
        )
        py.chmod(0o755)
        self.verify_prints("FAIL test -- No such file or directory")
        res = self.hook([])
        self.assertEqual(res.returncode, 2)
        self.assertIn("No such file", res.stderr)
        self.assertTrue(res.stdout.strip())  # blank stdout would turn this exit 2 into a non-blocking error

    def test_allows_with_red_run_or_exemption(self):
        self.assert_allowed(self.hook([result_line("FAIL test -- 1 failed"), result_line("PASS test")]))
        self.assert_allowed(self.hook([result_line("PASS test")], last="Red: n/a -- \u201cdocs\u201d only"))

    def test_second_stop_allowed(self):
        self.assert_allowed(self.hook([result_line("PASS test")], active=True))

    def assert_allowed(self, res):
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)


if __name__ == "__main__":
    unittest.main()
