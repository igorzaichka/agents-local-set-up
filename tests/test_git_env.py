"""Tests never touch the repository whose commit hook runs them (tests/git_env.py).

Run: python -m unittest discover -s tests
"""

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
RUNS_GIT = re.compile(r"""which\("git"\)|\[\s*"git"|run\(\s*"git"|git\(""")


class GitEnv(unittest.TestCase):
    def test_import_drops_the_variables_a_commit_hook_exports(self):
        code = "import git_env, os; print([v for v in git_env.REPO_VARS if v in os.environ])"
        env = {**os.environ, "GIT_DIR": "decoy", "GIT_INDEX_FILE": "decoy/index", "GIT_WORK_TREE": "decoy"}
        r = subprocess.run([sys.executable, "-c", code], cwd=TESTS, env=env, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "[]", r.stderr)

    def test_every_test_that_runs_git_imports_it(self):
        for f in TESTS.glob("test_*.py"):
            text = f.read_text(encoding="utf-8")
            if f.name != Path(__file__).name and RUNS_GIT.search(text):
                with self.subTest(file=f.name):
                    self.assertRegex(text, r"(?m)^import git_env\b")


if __name__ == "__main__":
    unittest.main()
