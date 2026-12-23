"""limits_check.py keeps docs/limits.md, code constants, plans and tests in step.

Run: python -m unittest discover -s tests
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECK = Path(__file__).resolve().parent.parent / "templates" / "factory" / "tools" / "quality" / "limits_check.py"

HEAD = (
    "| Constant | Value | Dim | Boundary (enforced at) | Over limit | Defined in | Test | Task |\n"
    "|---|---|---|---|---|---|---|---|\n"
)


def row(name, value, test="tests/test_upload.py::test_size"):
    return f"| `{name}` | {value} | size | upload() | reject | src/upload.py | `{test}` | T-1 |\n"


class LimitsCheck(unittest.TestCase):
    def run_in(self, files):
        with tempfile.TemporaryDirectory() as d:
            for rel, text in files.items():
                p = Path(d) / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")
            r = subprocess.run([sys.executable, str(CHECK), "--root", d], capture_output=True, text=True)
            return r.returncode, r.stdout

    def base(self, **extra):
        files = {
            "src/upload.py": "MAX_UPLOAD_BYTES = 10_485_760\n",
            "tests/test_upload.py": "def test_size(): pass\n",
            "docs/limits.md": "# Limits\n" + HEAD + row("MAX_UPLOAD_BYTES", "10485760"),
        }
        files.update(extra)
        return files

    def test_clean_registry_passes(self):
        code, out = self.run_in(self.base())
        self.assertEqual(code, 0, out)

    def test_value_mismatch_fails(self):
        code, out = self.run_in(self.base(**{"src/upload.py": "MAX_UPLOAD_BYTES = 5\n"}))
        self.assertEqual(code, 1)
        self.assertIn("!=", out)

    def test_products_are_compared(self):
        code, out = self.run_in(self.base(**{"src/upload.py": "MAX_UPLOAD_BYTES = 10 * 1024 * 1_024\n"}))
        self.assertEqual(code, 0, out)
        code, out = self.run_in(self.base(**{"src/upload.py": "MAX_UPLOAD_BYTES = 24 * 1024 * 1024\n"}))
        self.assertEqual(code, 1)
        self.assertIn("!=", out)

    def test_unregistered_limit_constant_fails(self):
        code, out = self.run_in(self.base(**{"src/api.ts": "export const MAX_PAGE_SIZE = 100;\n"}))
        self.assertEqual(code, 1)
        self.assertIn("MAX_PAGE_SIZE not registered", out)

    def test_constants_in_tests_ignored(self):
        code, out = self.run_in(self.base(**{"tests/test_x.py": "MAX_FAKE = 3\n"}))
        self.assertEqual(code, 0, out)

    def test_missing_or_absent_test_fails(self):
        reg = "# Limits\n" + HEAD + row("MAX_UPLOAD_BYTES", "10485760", test="tests/test_gone.py::t")
        code, out = self.run_in(self.base(**{"docs/limits.md": reg}))
        self.assertEqual(code, 1)
        self.assertIn("test file not found", out)

    def test_duplicate_row_fails(self):
        reg = "# Limits\n" + HEAD + row("MAX_UPLOAD_BYTES", "10485760") * 2
        code, out = self.run_in(self.base(**{"docs/limits.md": reg}))
        self.assertIn("registered twice", out)

    def test_plan_rows_must_be_registered_and_unbounded_needs_reason(self):
        plan = (
            "## Limits\n| Boundary | Dim | Constant = value | Enforced at | Over limit | B |\n"
            "|---|---|---|---|---|---|\n"
            "| fetch | size | MAX_BODY = 5 | f | reject | B1 |\n| feed | count | unbounded | f | — | B2 |\n## Next\n"
        )
        code, out = self.run_in(self.base(**{".speckit/t1/plan.md": plan}))
        self.assertEqual(code, 1)
        self.assertIn("MAX_BODY not registered", out)
        self.assertIn("needs a reason", out)


if __name__ == "__main__":
    unittest.main()
