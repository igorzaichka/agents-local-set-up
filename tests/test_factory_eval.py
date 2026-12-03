"""factory-eval grading: check_run.py stream/review checks and compare.py baseline logic.

Run: python -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

EVAL = Path(__file__).resolve().parent.parent / "factory-eval"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"factory_eval_{name}", EVAL / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(mod)
    sys.dont_write_bytecode = False
    return mod


cr = load("check_run")
cmp = load("compare")
WT = "/work/slugkit/.claude/worktrees/demo-001-slugify"


def agent(tid, stage, prompt=""):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": "Agent",
            "input": {"subagent_type": stage, "prompt": prompt}}]}}  # fmt: skip


def done(tid, status="completed"):
    return {"type": "system", "subtype": "task_notification", "tool_use_id": tid, "status": status}


def tool_result(parent, text):
    return {"type": "user", "parent_tool_use_id": parent,
            "message": {"content": [{"type": "tool_result", "content": text}]}}  # fmt: skip


def stream(dev_output="FAIL test -- Ran 3 tests", review_prompt="Red: FAIL test", result="approved", ok=True):
    return [
        {"type": "system", "subtype": "init", "cwd": WT},
        agent("a1", "intake"),
        done("a1"),
        agent("a2", "dev"),
        tool_result("a2", dev_output),
        done("a2"),
        agent("a3", "review", review_prompt),
        done("a3"),
        {
            "type": "result",
            "subtype": "success" if ok else "error",
            "is_error": not ok,
            "num_turns": 5,
            "total_cost_usd": 0.4,
            "result": result,
        },  # fmt: skip
    ]


APPROVED = {"slices": 1, "review_cycles": 1, "approved": True, "first_pass": True, "complexity": 0}


def with_qa(events):
    """Insert a completed qa stage before review."""
    i = next(k for k, e in enumerate(events) if "a3" in json.dumps(e))
    return events[:i] + [agent("q1", "qa"), done("q1")] + events[i:]


class CheckRun(unittest.TestCase):
    def checks(self, events, review=APPROVED, main_dirty=False, verify_ok=True, expect=None):
        return cr.grade(cr.stream_facts(events), review, main_dirty, verify_ok, expect)

    def test_expected_slices(self):
        self.assertFalse(self.checks(stream(), expect={"min_slices": 2})["slices_expected"])
        two = APPROVED | {"slices": 2}
        self.assertTrue(self.checks(stream(), review=two, expect={"min_slices": 2})["slices_expected"])

    def test_qa_required_from_medium_complexity(self):
        medium = APPROVED | {"complexity": 1}
        self.assertFalse(self.checks(stream(), review=medium)["qa_when_required"])
        self.assertTrue(self.checks(with_qa(stream()), review=medium)["qa_when_required"])
        self.assertTrue(self.checks(stream())["qa_when_required"])  # small: qa may be skipped
        self.assertTrue(self.checks(stream(), review=APPROVED | {"complexity": -1})["qa_when_required"])
        self.assertFalse(self.checks(stream(), expect={"qa": True})["qa_when_required"])  # task demands qa
        self.assertTrue(self.checks(with_qa(stream()), expect={"qa": True})["qa_when_required"])

    def test_good_run_passes_every_check(self):
        self.assertTrue(all(self.checks(stream()).values()), self.checks(stream()))

    def test_dev_without_red_fails_test_first(self):
        self.assertFalse(self.checks(stream(dev_output="PASS test"))["test_first"])

    def test_red_na_with_reason_in_review_prompt_counts(self):
        ev = stream(dev_output="PASS test", review_prompt="Red: n/a -- style-only fix cycle")
        self.assertTrue(self.checks(ev)["test_first"])
        self.assertFalse(self.checks(stream(dev_output="PASS test", review_prompt="Red: missing"))["test_first"])

    @staticmethod
    def fix_cycle(
        first="FAIL test", report="Red: n/a -- style-only fix cycle", slices=("S1", "S1"), review="Red: FAIL"
    ):
        """dev, review, fix-cycle dev (no red step, `report`), review with the slice's earlier `Red:` line."""

        def say(tid, text):
            return {
                "type": "assistant",
                "parent_tool_use_id": tid,
                "message": {"content": [{"type": "text", "text": text}]},
            }

        ev = stream(dev_output=first)
        for b in ev[3]["message"]["content"]:
            b["input"]["prompt"] = f"Slice: {slices[0]}."
        cycle = [
            agent("a4", "dev", f"Slice: {slices[1]}."),
            tool_result("a4", "PASS test"),
            say("a4", report),
            done("a4"),
        ]
        cycle += [agent("a5", "review", review), done("a5")]
        return ev[:-1] + cycle + ev[-1:]

    def test_fix_cycle_may_rely_on_the_slices_earlier_red(self):
        self.assertTrue(self.checks(self.fix_cycle())["test_first"])
        for name, kw in {
            "no n/a line in dev's report": {"report": "done"},
            "n/a without a reason": {"report": "Red: n/a"},
            "first run of the slice was never red": {"first": "PASS test"},
            "the red belongs to another slice": {"slices": ("S1", "S2")},
            "review was told the proof is missing": {"review": "Red: missing"},
        }.items():
            with self.subTest(name):
                self.assertFalse(self.checks(self.fix_cycle(**kw))["test_first"])

    def test_red_and_exempt_run_does_not_cover_for_another(self):
        # First dev run: red and `n/a` in its review prompt. Second: neither.
        ev = self.fix_cycle(report="done")
        for b in ev[6]["message"]["content"]:
            b["input"]["prompt"] = "Red: n/a -- docs only"
        self.assertFalse(self.checks(ev)["test_first"])

    def test_red_seen_in_another_stage_does_not_count_for_dev(self):
        ev = stream(dev_output="PASS test")
        ev.insert(3, tool_result("a1", "FAIL test -- intake ran tests"))
        self.assertFalse(self.checks(ev)["test_first"])

    def test_missing_or_unfinished_stage_fails(self):
        ev = [e for e in stream() if e.get("tool_use_id") != "a3"]  # review never completed
        self.assertFalse(self.checks(ev)["stages_ran"])

    def test_error_code_and_failed_result(self):
        c = self.checks(stream(result="[E004] Cannot create worktree", ok=False))
        self.assertFalse(c["no_error_codes"])
        self.assertFalse(c["run_completed"])

    def test_main_checkout_and_worktree(self):
        ev = stream()
        ev[0]["cwd"] = "/work/slugkit"
        c = self.checks(ev, main_dirty=True)
        self.assertFalse(c["in_worktree"])
        self.assertFalse(c["main_untouched"])

    def test_review_log_latest_entry_decides(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / ".speckit" / "x" / "review.md"
            f.parent.mkdir(parents=True)
            f.write_text(
                "## S1 cycle 1 -- Verdict: changes-requested\n---\n## S1 cycle 2 -- Verdict: approved\n"
                "---\n## S2 cycle 1 -- Verdict: approved\n",
                encoding="utf-8",
            )
            (f.parent / "plan.md").write_text("# Plan\n- **Complexity:** medium\n", encoding="utf-8")
            r = cr.review_facts(Path(d))
        self.assertEqual(r, {"slices": 2, "review_cycles": 3, "approved": True, "first_pass": False, "complexity": 1})
        self.assertEqual(cr.review_facts(None)["complexity"], -1)


def run(passed=True, **measures):
    base = {"wall_min": 10, "cost_usd": 1.0, "orchestrator_turns": 10, "review_cycles": 2, "pipeline_tokens": 1000}
    return {"rev": "r", "checks": {"verify_green": passed}, "measures": base | measures | {"first_pass": True}}


class Compare(unittest.TestCase):
    def test_check_failure_beats_everything(self):
        _, rc = cmp.compare(cmp.summarize([run(), run(passed=False)]), None)
        self.assertEqual(rc, cmp.EXIT_CHECK)

    def test_median_within_tolerance_is_ok(self):
        base = cmp.summarize([run()])
        _, rc = cmp.compare(cmp.summarize([run(cost_usd=1.4), run(cost_usd=1.2)]), base)
        self.assertEqual(rc, cmp.EXIT_OK)

    def test_median_over_tolerance_regresses(self):
        base = cmp.summarize([run()])
        lines, rc = cmp.compare(cmp.summarize([run(cost_usd=1.6), run(cost_usd=1.7)]), base)
        self.assertEqual(rc, cmp.EXIT_REGRESSION)
        self.assertTrue(any(ln.startswith("WORSE cost_usd") for ln in lines), lines)

    def test_one_outlier_run_does_not_regress(self):
        base = cmp.summarize([run(), run()])
        _, rc = cmp.compare(cmp.summarize([run(), run(), run(wall_min=100)]), base)
        self.assertEqual(rc, cmp.EXIT_OK)

    def test_no_baseline_reports_without_failing(self):
        lines, rc = cmp.compare(cmp.summarize([run()]), None)
        self.assertEqual(rc, cmp.EXIT_OK)
        self.assertIn("     cost_usd: 1.0 (baseline None)", lines)

    def test_runs_grouped_by_task_legacy_id_is_default_task(self):
        groups = cmp.by_task([run() | {"task": "DEMO-001"}, run() | {"task": "fix-truncate"}, run()])
        self.assertEqual(sorted(groups), ["fix-truncate", "slugify"])
        self.assertEqual(len(groups["slugify"]), 2)

    def test_baseline_per_task_and_legacy_format(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "baseline.json"
            self.assertEqual(cmp.baseline_tasks(p), {})
            p.write_text(json.dumps(cmp.summarize([run()])), encoding="utf-8")
            self.assertEqual(list(cmp.baseline_tasks(p)), ["slugify"])

    def test_update_baseline_merges_tasks_and_refuses_failures(self):
        with tempfile.TemporaryDirectory() as d:
            files = {}
            for name, res in {"a": run() | {"task": "slugify"}, "b": run(passed=False) | {"task": "batch-cli"}}.items():
                files[name] = Path(d) / f"{name}.json"
                files[name].write_text(json.dumps(res), encoding="utf-8")
            base = Path(d) / "baseline.json"
            args = ["--baseline", str(base), "--update-baseline"]
            self.assertEqual(cmp.main([*args, str(files["a"])]), cmp.EXIT_OK)
            self.assertEqual(cmp.main([*args, str(files["b"])]), cmp.EXIT_CHECK)  # failing task: no write
            self.assertEqual(list(json.loads(base.read_text(encoding="utf-8"))["tasks"]), ["slugify"])
            self.assertEqual(cmp.main(["--baseline", str(base), str(files["a"]), str(files["b"])]), cmp.EXIT_CHECK)


class Render(unittest.TestCase):
    def test_red_shown_when_step_line_was_cut(self):
        import json
        import subprocess

        ev = [
            agent("a2", "dev"),
            {"type": "assistant", "parent_tool_use_id": "a2", "message": {"content": [{"type": "tool_use",
             "id": "v1", "name": "Bash", "input": {"command": "tools/verify.sh test-touched 2>&1 | tail -8"}}]}},
            {"type": "user", "parent_tool_use_id": "a2", "message": {"content": [{"type": "tool_result",
             "tool_use_id": "v1", "content": "    test_B1 (t.T.test_B1) ... FAIL\n  AssertionError: '' != 'a'"}]}},
        ]  # fmt: skip
        res = subprocess.run(
            [sys.executable, "-I", str(EVAL / "render.py")],
            input="\n".join(json.dumps(e) for e in ev),
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertIn("red: 1 failing test case(s) AssertionError: '' != 'a'", res.stdout)
        self.assertIn("$ tools/verify.sh test-touched", res.stdout)
        self.assertNotIn("tail", res.stdout)

    def test_commands_inside_heredoc_bodies_are_not_shown(self):
        import json
        import subprocess

        cmd = (
            "python tools/factory/persist_review.py add x S1 1 <<'EOF'\n"
            "Verdict: approved\nran `tools/verify.sh all` ok\nEOF"
        )
        ev = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "b1", "name": "Bash",
               "input": {"command": cmd}}]}}]  # fmt: skip
        res = subprocess.run(
            [sys.executable, "-I", str(EVAL / "render.py")],
            input=json.dumps(ev[0]),
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertIn("verdict S1 cycle 1: approved", res.stdout)
        self.assertNotIn("$ tools/verify.sh", res.stdout)


if __name__ == "__main__":
    unittest.main()
