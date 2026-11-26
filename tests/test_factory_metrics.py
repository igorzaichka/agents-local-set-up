"""factory-metrics.py --reviews: review cycles, first-pass approval, tokens per task.

Run: python -m unittest discover -s tests
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "templates" / "factory" / "tools" / "factory-metrics.py"
spec = importlib.util.spec_from_file_location("factory_metrics", SCRIPT)
fm = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True  # keep __pycache__ out of templates/factory
spec.loader.exec_module(fm)
sys.dont_write_bytecode = False


def entry(sl: str, cycle: int, verdict: str) -> str:
    return f"## {sl} cycle {cycle} -- Verdict: {verdict}\nbody\n"


class ReviewStats(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, slug: str, *entries: str) -> None:
        d = self.root / ".speckit" / slug
        d.mkdir(parents=True)
        (d / "review.md").write_text("\n---\n".join(entries), encoding="utf-8")

    def test_cycles_and_first_pass(self):
        # a: S1 first pass, S2 approved on cycle 2; b: single slice first pass; c: legacy (no entries)
        self.write("a", entry("S1", 1, "approved"), entry("S2", 1, "changes-requested"), entry("S2", 2, "approved"))
        self.write("b", entry("S1", 1, "approved"))
        self.write("c", "Verdict: approved\n")
        r = fm.review_stats(self.root)
        self.assertEqual((r["tasks"], r["legacy"], r["slices"], r["approved_tasks"]), (2, 1, 3, 2))
        self.assertEqual(r["cycles_per_task"], 2.0)  # (3 + 1) / 2
        self.assertEqual(r["cycles_per_slice"], 1.33)  # 4 / 3
        self.assertEqual(r["first_pass_slice_pct"], 66.7)  # 2 / 3
        self.assertEqual(r["first_pass_task_pct"], 50.0)  # b only

    def test_unapproved_last_cycle_not_counted_approved(self):
        self.write("a", entry("S1", 1, "approved"), entry("S1", 2, "changes-requested"))
        self.assertEqual(fm.review_stats(self.root)["approved_tasks"], 0)

    def test_prose_verdict_is_no_entry(self):
        self.write("a", "We discussed ## S1 cycle 1 -- Verdict: approved inline\n")
        self.assertEqual(fm.review_stats(self.root)["tasks"], 0)

    def test_empty_repo(self):
        r = fm.review_stats(self.root)
        self.assertEqual((r["tasks"], r["first_pass_slice_pct"], r["cycles_per_task"]), (0, 0, 0))

    def test_per_task_counts_pipeline_stages_only(self):
        res = {
            "orchestrator": {"runs": 2, "input_tokens": 100, "output_tokens": 10},
            "dev": {"runs": 3, "input_tokens": 1000, "output_tokens": 90},
            "general-purpose": {"runs": 1, "input_tokens": 10**6, "output_tokens": 10**5},
        }
        self.assertEqual(
            fm.per_task(res), {"orchestrator_runs": 2, "tokens_per_task": 600, "output_tokens_per_task": 50}
        )
        self.assertEqual(fm.per_task({})["tokens_per_task"], 0)

    def test_cli_json_with_repo(self):
        self.write("a", entry("S1", 1, "approved"))
        out = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--repo", str(self.root), "--reviews", "--json"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertEqual(json.loads(out)["reviews"]["first_pass_task_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
