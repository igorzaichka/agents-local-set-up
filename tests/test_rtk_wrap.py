"""RTK wrapper (claude/hooks/rtk-wrap.py): force-allows read-only Bash only, never write-capable options.

Run: python -m unittest discover -s tests
"""

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "claude" / "hooks" / "rtk-wrap.py"
spec = importlib.util.spec_from_file_location("rtk_wrap", HOOK)
rtk_wrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rtk_wrap)


class ReadOnly(unittest.TestCase):
    def test_allowed(self):
        for cmd in [
            "ls | sort",
            "cat a.txt | sort -u | uniq -c",
            "git diff",
            "git diff --stat HEAD~1",
            "git log --oneline -5",
            "git show HEAD",
            "tree",
            "tree -L 2 src",
            "find . -name x",
            "find . -type f -print | wc -l",
            "rg --pretty foo",
            "ls && git status",
        ]:
            with self.subTest(cmd=cmd):
                self.assertTrue(rtk_wrap.read_only_command(cmd))

    def test_write_options_not_allowed(self):
        for cmd in [
            "cat a | sort -o out.txt",
            "cat a | sort -oout.txt",
            "cat a | sort -uo out.txt",
            "cat a | sort --output out.txt",
            "cat a | sort --output=out.txt",
            "cat a | sort --compress-program=sh",
            "cat a | uniq - out.txt",
            "git diff --output=out.patch",
            "git diff --output out.patch",
            "git log --output=out.txt",
            "git show --output=out.txt HEAD",
            "git -cdiff.external=sh diff",
            "tree -o out.txt",
            "tree -oout.txt",
            "tree -R -H . -L 1",
            "find . -fprint out.txt",
            "find . -fprint0 out.txt",
            "find . -fprintf out.txt %p",
            "find . -fls out.txt",
            "find . -delete",
            "find . -del''ete",
            "find . -exec rm {} +",
            "find . -execdir rm {} +",
            "find . -ok rm {} ;",
            "find . -okdir rm {} +",
            "rg --pre=sh foo",
            "ls && git diff --output=x",
            "git status; tree -o x",
        ]:
            with self.subTest(cmd=cmd):
                self.assertFalse(rtk_wrap.read_only_command(cmd))


class Hook(unittest.TestCase):
    def test_write_option_gets_no_output(self):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git diff --output=x"}})
        res = subprocess.run([sys.executable, str(HOOK)], input=payload.encode(), capture_output=True)
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout, b"")


if __name__ == "__main__":
    unittest.main()
