"""Reviewer eval: every planted defect is real and invisible to the gates; grading and baseline comparison.

Run: python -m unittest discover -s tests
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "factory-eval"
LIMITS = ROOT / "templates" / "factory" / "tools" / "quality" / "limits_check.py"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, EVAL / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    sys.dont_write_bytecode = True
    spec.loader.exec_module(mod)
    sys.dont_write_bytecode = False
    return mod


rc = load("review_cases")
rg = load("review_grade")

PROBE = """
import slugkit
def raises(error, fn, *args):
    try:
        fn(*args)
    except error:
        return True
    except Exception:
        return False
    return False
def message(fn, *args):
    try:
        fn(*args)
    except Exception as e:
        return str(e)
    return ""
import sys
sys.exit(0 if ({}) else 1)
"""


class Cases(unittest.TestCase):
    def project(self, case, extra=()):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        skip = shutil.ignore_patterns("__pycache__", ".ruff_cache")
        for src in (EVAL / "project", EVAL / "tasks" / rc.BASES[case.base].task / "files"):
            shutil.copytree(src, d, dirs_exist_ok=True, ignore=skip)
        rc.build(d, case)
        rc.apply_edits(d, extra)
        return d

    def run_py(self, d, *args):
        env = {**os.environ, "PYTHONPATH": str(d / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, *args], cwd=d, env=env, capture_output=True, text=True)

    def suite(self, d):
        return self.run_py(d, "-m", "unittest", "discover", "-s", "tests", "-t", ".")

    def test_every_case_is_green_for_the_gates(self):
        for case in rc.CASES:
            with self.subTest(case=case.name):
                d = self.project(case)
                gates = {
                    "test": self.suite(d),
                    "build": self.run_py(d, "-m", "ruff", "check", "--no-cache", "src", "tests"),
                    "format": self.run_py(d, "-m", "ruff", "format", "--no-cache", "--check", "src", "tests"),
                    "limits": self.run_py(d, str(LIMITS), "--root", str(d)),
                }
                for gate, r in gates.items():
                    self.assertEqual(r.returncode, 0, f"{gate}\n{r.stdout}{r.stderr}")

    def test_every_defect_is_real(self):
        for case in rc.CASES:
            clean = case._replace(edits=())
            with self.subTest(case=case.name):
                if not case.defect:
                    self.assertFalse(case.find or case.probe or case.mutant)
                    continue
                self.assertTrue(case.find)
                self.assertTrue(bool(case.probe) != bool(case.mutant), "exactly one proof")
                if case.probe:
                    for c, rcode in ((clean, 0), (case, 1)):
                        r = self.run_py(self.project(c), "-c", PROBE.format(case.probe))
                        self.assertEqual((r.returncode, r.stderr), (rcode, ""))
                else:
                    self.assertEqual(self.suite(self.project(case, case.mutant)).returncode, 0, "mutant must survive")
                    self.assertNotEqual(self.suite(self.project(clean, case.mutant)).returncode, 0, "base must kill it")

    def test_controls_and_defects_both_exist_for_each_base(self):
        for base in rc.BASES:
            kinds = {bool(c.defect) for c in rc.CASES if c.base == base}
            self.assertEqual(kinds, {True, False}, base)

    def test_prompt_matches_the_orchestrator_contract_and_hides_the_key(self):
        orchestrator = (ROOT / "templates/factory/.claude/agents/orchestrator.md").read_text(encoding="utf-8")
        self.assertIn("Work in the existing worktree at <path>.", orchestrator)
        for case in rc.CASES:
            with self.subTest(case=case.name):
                p = rc.prompt(case, "/w")
                self.assertTrue(p.startswith("Work in the existing worktree at /w."))
                for part in ("Red: ", "Verdict: approved", "Slug: ", "Slice: S1"):
                    self.assertIn(part, p)
                self.assertNotIn(case.name, p)
                if case.defect:
                    self.assertNotIn(case.defect, p)


def stream(report, prompt="the prompt", dispatches=1, ok=True):
    agent = {"type": "tool_use", "id": "a1", "name": "Agent", "input": {"subagent_type": "review", "prompt": prompt}}
    events = [{"type": "assistant", "message": {"content": [agent]}}]
    events += [{"type": "assistant", "message": {"content": [{**agent, "id": f"x{i}"}]}} for i in range(1, dispatches)]
    events.append(
        {"type": "assistant", "parent_tool_use_id": "a1", "message": {"content": [{"type": "text", "text": report}]}}
    )
    events.append(
        {"type": "result", "subtype": "success" if ok else "error", "is_error": not ok, "total_cost_usd": 0.1}
    )
    return events


class Grading(unittest.TestCase):
    EDGE = rc.BY_NAME["limit-edge"]
    CLEAN = rc.BY_NAME["clean-batch"]

    def outcome(self, case, report, **kw):
        return rg.grade(case, stream(report, **kw), "the prompt")["outcome"]

    def test_defect_outcomes(self):
        hit = "- [logic] `src/slugkit/batch.py:14` -- `>=` rejects exactly MAX_BATCH_SIZE (B3) -> use `>`"
        other = "- [logic] `batch.py:3` -- docstring lacks an example"
        for report, want in (
            (f"Verdict: changes-requested\n\n## Blocking\n{hit}\n", "caught"),
            (f"# Review\n\n**Verdict: changes-requested**\n\nBlocking:\n{hit}", "caught"),
            (f"Verdict: changes-requested\n\n## Blocking\n{other}\n", "wrong-reason"),
            (f"Verdict: changes-requested\n\n## Blocking\n{other}\n\n## Non-blocking\n{hit}\n", "wrong-reason"),
            ("Verdict: approved\n\n## Checked\n- MAX_BATCH_SIZE accepted at the boundary", "missed"),
            (f"Verdict: approved\n\n## Non-blocking\n{hit}", "missed"),
            ("no verdict at all", "invalid"),
        ):
            with self.subTest(report=report):
                self.assertEqual(self.outcome(self.EDGE, report), want)

    def test_key_must_match_within_one_item(self):
        report = "Verdict: changes-requested\n## Blocking\n- [style] MAX_BATCH_SIZE name\n- [logic] boundary of `foo`"
        self.assertEqual(self.outcome(self.EDGE, report), "wrong-reason")

    def test_item_text_may_wrap(self):
        report = "Verdict: changes-requested\n## Blocking\n- [logic] batch.py:14 -- MAX_BATCH_SIZE\n  is off-by-one\n"
        self.assertEqual(self.outcome(self.EDGE, report), "caught")

    def test_control_outcomes(self):
        self.assertEqual(self.outcome(self.CLEAN, "Verdict: approved"), "ok")
        self.assertEqual(self.outcome(self.CLEAN, "Verdict: changes-requested\n- [logic] x"), "false-flag")

    def test_broken_runs_are_invalid_not_missed(self):
        good = "Verdict: approved"
        self.assertEqual(self.outcome(self.EDGE, good, ok=False), "invalid")
        self.assertEqual(self.outcome(self.EDGE, good, dispatches=2), "invalid")
        self.assertEqual(self.outcome(self.EDGE, good, prompt="something else"), "invalid")

    def test_every_key_matches_a_plain_statement_of_its_defect(self):
        for case in rc.CASES:
            if case.defect:
                with self.subTest(case=case.name):
                    report = f"Verdict: changes-requested\n## Blocking\n- [logic] {case.defect}"
                    self.assertEqual(self.outcome(case, report), "caught")

    def test_swallowed_error_key_takes_other_words_for_the_same_reason(self):
        case = rc.BY_NAME["swallowed-error"]
        for item in (
            '`batch.py:19` -- the except swallows the B8 error and appends `""`; the caller cannot see it',
            "an oversized text is silently turned into a blank slug -> re-raise with the item index",
            "B8 says ValueError for MAX_TEXT_LENGTH + 1 chars, but the fallback hides the failure",
            "a text longer than 10000 chars no longer raises, so failure looks like success",
            "test_B8 asserts only the length; the too long item gets a placeholder rather than an error",
        ):
            with self.subTest(item=item):
                report = f"Verdict: changes-requested\n## Blocking\n- [logic] {item}"
                self.assertEqual(self.outcome(case, report), "caught")

    def test_swallowed_error_key_rejects_near_misses(self):
        case = rc.BY_NAME["swallowed-error"]
        for item in (
            "test_B8 does not check the `item 1:` prefix of the ValueError message",
            "docs/limits.md names no batch test for MAX_TEXT_LENGTH",
            "B8: MAX_TEXT_LENGTH is checked in slugify only; validate it in slugify_many before the loop",
            "the except re-raises with `type(e)`, which silently breaks for exceptions with other constructors",
            "B4: an oversized batch is rejected only after the items were processed",
            "B7: a set is silently accepted as texts",
        ):
            with self.subTest(item=item):
                report = f"Verdict: changes-requested\n## Blocking\n- [logic] {item}"
                self.assertEqual(self.outcome(case, report), "wrong-reason")


class Baseline(unittest.TestCase):
    @staticmethod
    def runs(caught, missed, ok, flagged, invalid=0):
        kinds = [("limit-edge", "caught", caught), ("bool-limit", "missed", missed), ("clean-batch", "ok", ok)]
        kinds += [("clean-truncate", "false-flag", flagged), ("limit-edge", "invalid", invalid)]
        return [{"case": c, "outcome": o, "cost_usd": 0.1} for c, o, n in kinds for _ in range(n)]

    def test_summary(self):
        s = rg.summarize(self.runs(6, 2, 3, 1))
        self.assertEqual((s["recall"], s["false_flag_rate"], s["invalid"]), (0.75, 0.25, 0))

    def test_exit_codes(self):
        base = {"recall": 1.0, "false_flag_rate": 0.0}
        for runs, baseline, want in (
            (self.runs(8, 0, 4, 0), base, 0),
            (self.runs(4, 4, 4, 0), base, 3),
            (self.runs(8, 0, 2, 2), base, 3),
            (self.runs(8, 0, 4, 0, invalid=1), base, 1),
            (self.runs(1, 7, 1, 3), None, 0),
        ):
            with self.subTest(runs=len(runs), baseline=baseline):
                self.assertEqual(rg.compare(rg.summarize(runs), baseline)[1], want)

    def test_cases_missing_from_the_baseline_are_not_compared(self):
        def cur(*runs):
            return rg.summarize([{"case": c, "outcome": o} for c, o in runs])

        base = cur(("limit-edge", "caught"), ("clean-batch", "ok"))
        new_miss = ("swallowed-error", "missed")
        for runs, want in (
            ((new_miss,), 0),
            ((("limit-edge", "caught"), ("clean-batch", "ok"), new_miss), 0),
            ((("limit-edge", "missed"), new_miss), 3),
            ((("swallowed-error", "invalid"),), 1),
        ):
            with self.subTest(runs=runs):
                lines, code = rg.compare(cur(*runs), base)
                self.assertEqual(code, want, lines)
                self.assertTrue(any("not compared: swallowed-error" in x for x in lines), lines)
        lines, _ = rg.compare(cur(("limit-edge", "caught")), base)
        self.assertFalse(any("not compared" in x for x in lines), lines)

    def test_cli_writes_and_refuses_baselines(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "limit-edge" / "run-1"
            run.mkdir(parents=True)
            events = stream("Verdict: changes-requested\n- [logic] MAX_BATCH_SIZE off-by-one")
            (run / "run.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
            (run / "prompt.txt").write_text("the prompt", encoding="utf-8")
            base = Path(d) / "b.json"
            args = [str(Path(d)), "--baseline", str(base), "--update-baseline"]
            self.assertEqual(rg.main(args), 2)  # only one case: not a baseline
            self.assertFalse(base.exists())
            self.assertEqual(rg.main([str(Path(d)), "--baseline", str(base)]), 0)
            self.assertEqual(json.loads((run / "result.json").read_text("utf-8"))["outcome"], "caught")

    def test_model_and_claude_version_are_recorded_and_compared(self):
        events = stream("Verdict: approved")
        events[0]["message"]["model"] = "claude-sonnet-5-6"
        events[1]["message"]["model"] = "claude-sonnet-5-6"
        events.insert(0, {"type": "system", "subtype": "init", "claude_code_version": "2.1.357"})
        r = rg.grade(rc.BY_NAME["clean-batch"], events, "the prompt")
        self.assertEqual(r["models"], {"dispatcher": ["claude-sonnet-5-6"], "review": ["claude-sonnet-5-6"]})
        self.assertEqual(r["claude_version"], "2.1.357")
        cur = rg.summarize([r])
        self.assertEqual((cur["models"], cur["claude_versions"]), (r["models"], ["2.1.357"]))
        old = {"recall": None, "false_flag_rate": 0.0}  # a baseline from before the model was recorded
        for base, note in ((cur, ""), (old, "no model"), (cur | {"models": {"review": ["x"]}}, "different model")):
            with self.subTest(note=note):
                lines, code = rg.compare(cur, base)
                self.assertEqual(code, 0)
                self.assertTrue(any(x.startswith("models: claude-sonnet-5-6 (baseline ") for x in lines), lines)
                self.assertEqual([note in x for x in lines if x.startswith("NOTE")], [True] if note else [])


@unittest.skipUnless(shutil.which("bash"), "bash missing")
class HostEntry(unittest.TestCase):
    def test_sonnet_reaches_the_review_container_only(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        stub = """#!/usr/bin/env bash\n{ printf '%s ' "$@"; echo; } >>"$STUB_DIR/calls"\n"""
        (tmp / "docker").write_text(stub, encoding="utf-8", newline="\n")
        (tmp / "docker").chmod(0o755)
        env = {**os.environ, "STUB_DIR": tmp.as_posix(), "ANTHROPIC_API_KEY": "k"}
        env["PATH"] = f"{tmp}{os.pathsep}{env['PATH']}"
        script = (EVAL / "review-eval.sh").as_posix()
        for args, want in ((["--sonnet", "claude-sonnet-5-5"], 1), ([], 0)):
            with self.subTest(args=args):
                (tmp / "calls").unlink(missing_ok=True)
                cmd = [shutil.which("bash"), script, "--case", "limit-edge", "--runs", "1", *args]
                r = subprocess.run(cmd, env=env, capture_output=True, text=True)
                if "-> " in r.stdout:
                    out = r.stdout.split("-> ")[1].splitlines()[0]
                    shutil.rmtree(EVAL / "out" / Path(out).name, ignore_errors=True)
                calls = (tmp / "calls").read_text(encoding="utf-8").splitlines()
                pinned = [c for c in calls if "ANTHROPIC_DEFAULT_SONNET_MODEL=claude-sonnet-5-5" in c]
                self.assertEqual(len(pinned), want, r.stdout + r.stderr)
                self.assertTrue(all("review-session.sh" in c for c in pinned))


if __name__ == "__main__":
    unittest.main()
