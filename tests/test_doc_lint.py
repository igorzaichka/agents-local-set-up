"""doc_lint.py flags "water" wording in structured docs.

Run: python -m unittest discover -s tests
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LINT = Path(__file__).resolve().parent.parent / "templates" / "factory" / "tools" / "docs" / "doc_lint.py"

CLEAN = """# Reset flow

1. Login screen → click `Forgot password?`.
2. Enter email → submit.

| Rule | Value |
|---|---|
| Link validity | 30 min |

```mermaid
flowchart TD
  A[The user opens the page] --> B
```

    indented code: the a an just maybe
"""

WATER = """# Reset

Please note that you will simply be asked to enter the email. It is shown later.
- The link might expire.
| Case | Note |
|---|---|
| Expired | this cell is a very long cell with far too many words in it to be a useful one fact cell |
"""


def run(text, *extra):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "doc.md"
        p.write_text(text, encoding="utf-8")
        args = [sys.executable, str(LINT), str(p), *extra]
        if extra and extra[0] == "--source":
            src = Path(d) / "orig.md"
            src.write_text(extra[1], encoding="utf-8")
            args = [sys.executable, str(LINT), str(p), "--source", str(src)]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
        return r.returncode, r.stdout


class DocLint(unittest.TestCase):
    def test_clean_doc_passes(self):
        code, out = run(CLEAN)
        self.assertEqual(code, 0, out)
        self.assertIn("violations: 0", out)

    def test_water_doc_fails_with_rules(self):
        code, out = run(WATER)
        self.assertEqual(code, 1)
        for rule in ("filler", "hedge", "article", "phrase", "multi-sentence", "long-cell"):
            with self.subTest(rule=rule):
                self.assertIn(f": {rule}:", out)

    def test_code_and_strings_ignored(self):
        code, out = run('Click `the very simply maybe button` → show "Please note the error".\n')
        self.assertEqual(code, 0, out)

    def test_reports_compression_vs_source(self):
        code, out = run(CLEAN, "--source", WATER * 3)
        self.assertRegex(out, r"words: \d+ → \d+ \(-\d+%\)")


if __name__ == "__main__":
    unittest.main()
