"""tools/check_schema.py: ignored schema-lag keys are dropped, every other error still fails.

Run: python -m unittest discover -s tests
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_schema as cs  # noqa: E402

SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "model": {"type": "string"},
        "permissions": {"type": "object", "additionalProperties": False, "properties": {"deny": {"type": "array"}}},
        "hooks": {
            "type": "object",
            "additionalProperties": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "hooks": {
                            "type": "array",
                            "items": {"type": "object", "additionalProperties": False, "properties": {"cmd": {}}},
                        }
                    },
                },
            },
        },
    },
}
IGNORES = ["permissions.newKey", "hooks.*[*].hooks[*].onFailure"]


def config(**extra):
    base = {
        "model": "x",
        "permissions": {"deny": [], "newKey": True},
        "hooks": {"Pre": [{"hooks": [{"cmd": "a", "onFailure": "block"}]}], "Post": [{"hooks": [{"cmd": "b"}]}]},
    }
    return base | extra


class CheckSchema(unittest.TestCase):
    def errors(self, data, ignores=IGNORES):
        return cs.check(data, SCHEMA, [cs.parse_path(p) for p in ignores])

    def test_ignored_keys_pass(self):
        self.assertEqual(self.errors(config()), [])

    def test_without_ignores_lag_keys_fail(self):
        errs = self.errors(config(), ignores=[])
        self.assertEqual(len(errs), 2, errs)

    def test_other_errors_still_reported(self):
        errs = self.errors(config(model=3, unknown=1))
        self.assertTrue(any(e.startswith("$.model:") for e in errs), errs)
        self.assertTrue(any("unknown" in e for e in errs), errs)

    def test_missing_paths_are_ignored(self):
        self.assertEqual(self.errors({"model": "x"}), [])

    def test_bad_path_rejected(self):
        for bad in ("", "a..b", "a[1]", "a.[*]x"):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                cs.parse_path(bad)

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            schema, good, bad = (Path(d) / n for n in ("s.json", "good.json", "bad.json"))
            schema.write_text(json.dumps(SCHEMA), encoding="utf-8")
            good.write_text(json.dumps(config()), encoding="utf-8")
            bad.write_text(json.dumps(config(model=3)), encoding="utf-8")
            run = lambda *f: subprocess.run(  # noqa: E731
                [sys.executable, str(ROOT / "tools" / "check_schema.py"), "--schema", str(schema)]
                + [a for p in IGNORES for a in ("--ignore", p)]
                + [str(x) for x in f],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run(good).returncode, 0)
            res = run(good, bad)
            self.assertEqual(res.returncode, 1)
            self.assertIn("bad.json::$.model", res.stdout)
            self.assertEqual(run(Path(d) / "missing.json").returncode, 2)


if __name__ == "__main__":
    unittest.main()
