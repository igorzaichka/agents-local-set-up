"""factory-eval grading: check_run.py stream/review checks and compare.py baseline logic.

Run: python -m unittest discover -s tests
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import git_env  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
BASH, GIT = shutil.which("bash"), shutil.which("git")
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
prep = load("prepare")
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


def said(model, tid=None):
    return {"type": "assistant", "parent_tool_use_id": tid, "message": {"model": model, "content": []}}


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

    def test_dev_stop_gate_is_checked_when_the_stream_has_hook_events(self):
        def hook(event, stdout=""):
            return {"type": "system", "subtype": "hook_response", "hook_event": event, "stdout": stdout}

        self.assertNotIn("dev_gate_ran", self.checks(stream()))
        self.assertFalse(self.checks([*stream(), hook("PreToolUse")])["dev_gate_ran"])
        block = hook("SubagentStop", json.dumps({"decision": "block", "reason": "FAIL test"}))
        events = [*stream(), block, hook("SubagentStop")]
        self.assertTrue(self.checks(events)["dev_gate_ran"])
        self.assertEqual(cr.stream_facts(events)["dev_gate_blocks"], 1)

    def test_foreground_stages_report_in_the_tool_result(self):
        # `run_in_background: false`: no task_notification, no text blocks; the Agent call's own result is the report.
        def ended(tid, text, error=False):
            block = {"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": error}
            return {"type": "user", "parent_tool_use_id": None, "message": {"content": [block]}}

        report = "Red: n/a -- style-only fix cycle"

        def foreground(events, **results):
            out = []
            for e in events:
                if e.get("type") == "assistant" and e["message"]["content"][0]["type"] == "text":
                    continue
                notified = e.get("subtype") == "task_notification"
                out.append(ended(e["tool_use_id"], results.get(e["tool_use_id"], "done")) if notified else e)
            return out

        self.assertTrue(all(self.checks(foreground(stream())).values()))
        self.assertTrue(self.checks(foreground(self.fix_cycle(), a4=report))["test_first"])
        self.assertFalse(self.checks(foreground(self.fix_cycle()))["test_first"])
        launched = [e for e in stream() if e.get("subtype") != "task_notification"]
        launched[2:2] = [ended("a1", "Async agent launched successfully.")]
        self.assertFalse(self.checks(launched)["stages_ran"])
        failed = foreground(stream())
        failed[2] = ended("a1", "error", error=True)
        self.assertFalse(self.checks(failed)["stages_ran"])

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


class ModelsUsed(unittest.TestCase):
    """The models come from the messages, never from the alias in the agent file or the Agent call."""

    def test_models_per_stage(self):
        ev = [
            {"type": "system", "subtype": "init", "model": "sonnet", "claude_code_version": "2.1.357"},
            said("claude-sonnet-5-6"),
            agent("a2", "dev"),
            said("claude-sonnet-5-6", "a2"),
            said("claude-opus-5-6", "a2"),  # a switch in the middle of a run
            said("<synthetic>", "a2"),
            {
                "type": "result",
                "modelUsage": {
                    "claude-sonnet-5-6[1m]": {"canonicalModel": "claude-sonnet-5-6"},
                    "claude-haiku-5": {},
                },
            },
        ]
        self.assertEqual(
            cr.models_used(ev),
            {
                "orchestrator": ["claude-sonnet-5-6"],
                "dev": ["claude-opus-5-6", "claude-sonnet-5-6"],
                "other": ["claude-haiku-5"],  # billed, but in no message of a stage
            },
        )
        self.assertEqual(cr.claude_version(ev), "2.1.357")
        self.assertEqual((cr.models_used([]), cr.claude_version([])), ({}, None))

    def test_recorded_in_the_result(self):
        with tempfile.TemporaryDirectory() as d:
            ev = [e | {"claude_code_version": "2.1.357"} if e.get("subtype") == "init" else e for e in stream()]
            f = Path(d) / "run.jsonl"
            f.write_text("\n".join(json.dumps(e) for e in [*ev, said("claude-sonnet-5-6")]), encoding="utf-8")
            r = subprocess.run(
                [sys.executable, str(EVAL / "check_run.py"), "--stream", str(f), "--main", d],
                capture_output=True,
                text=True,
            )
        out = json.loads(r.stdout)
        self.assertEqual(out["claude_version"], "2.1.357")
        self.assertEqual(out["models"], {"orchestrator": ["claude-sonnet-5-6"]})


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

    @staticmethod
    def on(model, version="2.1.357", **stages):
        return run() | {"claude_version": version, "models": {"dev": [model], "review": [model]} | stages}

    def test_same_model_as_the_baseline(self):
        base = cmp.summarize([self.on("claude-sonnet-5-6")])
        self.assertEqual(base["models"], {"dev": ["claude-sonnet-5-6"], "review": ["claude-sonnet-5-6"]})
        self.assertEqual(base["claude_versions"], ["2.1.357"])
        # qa is optional: a stage only one side ran is no difference
        lines, _ = cmp.compare(cmp.summarize([self.on("claude-sonnet-5-6", qa=["claude-sonnet-5-6"])]), base)
        self.assertIn("models: claude-sonnet-5-6 (baseline claude-sonnet-5-6)", lines)
        self.assertIn("claude: 2.1.357 (baseline 2.1.357)", lines)
        self.assertFalse([x for x in lines if x.startswith("NOTE")])

    def test_other_or_unknown_baseline_model_is_said(self):
        cur = cmp.summarize([self.on("claude-sonnet-5-6")])
        lines, rc = cmp.compare(cur, cmp.summarize([self.on("claude-sonnet-5-5", "2.1.326")]))
        self.assertEqual(rc, cmp.EXIT_OK)
        self.assertIn("models: claude-sonnet-5-6 (baseline claude-sonnet-5-5)", lines)
        self.assertIn("claude: 2.1.357 (baseline 2.1.326)", lines)
        self.assertTrue(any(x.startswith("NOTE") and "different model" in x for x in lines), lines)
        lines, _ = cmp.compare(cur, cmp.summarize([run()]))
        self.assertIn("models: claude-sonnet-5-6 (baseline not recorded)", lines)
        self.assertTrue(any(x.startswith("NOTE") and "no model" in x for x in lines), lines)
        lines, _ = cmp.compare(cur, None)
        self.assertFalse([x for x in lines if x.startswith("NOTE")])

    def test_models_that_differ_by_stage_are_named_by_stage(self):
        mixed = cmp.summarize([self.on("claude-sonnet-5-6", review=["claude-opus-5-6"])])
        lines, _ = cmp.compare(mixed, cmp.summarize([self.on("claude-opus-5-6", dev=["claude-sonnet-5-6"])]))
        text = "dev claude-sonnet-5-6, review claude-opus-5-6"
        self.assertIn(f"models: {text} (baseline {text})", lines)
        lines, _ = cmp.compare(
            mixed, cmp.summarize([self.on("claude-sonnet-5-6", dev=["claude-opus-5-6"])])
        )  # same two models, swapped
        self.assertTrue(any("different model" in x for x in lines), lines)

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


class Prepare(unittest.TestCase):
    def template(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        for rel in ("tools/verify.sh", "backlog/config.yml", "tools/quality/limits_check.py"):
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / "templates" / "factory" / rel, d / rel)
        return d

    def test_fills_every_functional_slot(self):
        d = self.template()
        self.assertEqual(prep.fill_functional(d), [])
        self.assertIn("unittest discover", (d / "tools/verify.sh").read_text(encoding="utf-8"))

    def test_a_template_it_does_not_know_is_named(self):
        d = self.template()
        f = d / "tools/verify.sh"
        text = f.read_text(encoding="utf-8").replace("<SLOT:build-cmd>", "<SLOT:compile-cmd>")
        text = text.replace("{ pre-commit run --all-files; }", "{ pre-commit run; }")  # no slot left behind: silent
        f.write_text(text, encoding="utf-8")
        problems = "\n".join(prep.fill_functional(d))
        self.assertIn("<SLOT:compile-cmd>", problems)
        self.assertIn("<SLOT:build-cmd>", problems)
        self.assertIn("pre-commit run --all-files", problems)


STUB = r"""#!/usr/bin/env bash
{ printf '%s\x1f' "$@"; printf '\x1e'; } >>"$STUB_DIR/calls"
[ "$1" = run ] || exit 0
for a in "$@"; do
  case "$a" in
    *:/template:ro) (cd "${a%:/template:ro}" && find . -type f) >"$STUB_DIR/template" ;;
    *:/out) echo '{"task": "slugify", "checks": {}, "measures": {"first_pass": true}}' >"${a%:/out}/result.json" ;;
  esac
done
"""


@unittest.skipUnless(BASH and GIT, "bash or git missing")
class HostEntry(unittest.TestCase):
    """eval.sh with a stub docker: what reaches the container."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "docker").write_text(STUB, encoding="utf-8", newline="\n")
        (self.tmp / "docker").chmod(0o755)
        self.env = {
            **os.environ,
            "STUB_DIR": self.tmp.as_posix(),
            "PATH": f"{self.tmp}{os.pathsep}{os.environ['PATH']}",
            "ANTHROPIC_API_KEY": "k",
        }

    def eval(self, *args):
        r = subprocess.run(
            [BASH, (EVAL / "eval.sh").as_posix(), "--task", "slugify", "--runs", "1", *args],
            env=self.env,
            capture_output=True,
            text=True,
        )
        if m := re.search(r"-> (\S+/out/[\d-]+)/", r.stdout):
            shutil.rmtree(EVAL / "out" / Path(m.group(1)).name, ignore_errors=True)
        return r

    def docker_run(self):
        calls = (self.tmp / "calls").read_text(encoding="utf-8").split("\x1e")
        return next(c.split("\x1f") for c in calls if c.startswith("run\x1f"))

    def test_default_is_the_working_tree_and_the_alias(self):
        r = self.eval()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        args = self.docker_run()
        self.assertFalse([a for a in args if "SONNET" in a or "/template" in a], args)

    def test_sonnet_pins_the_alias(self):
        r = self.eval("--sonnet", "claude-sonnet-5-5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ANTHROPIC_DEFAULT_SONNET_MODEL=claude-sonnet-5-5", self.docker_run())

    def test_template_ref_mounts_that_revision_and_names_it(self):
        r = self.eval("--template-ref", "HEAD")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        args = self.docker_run()
        sha = subprocess.run([GIT, "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
        rev = next(a for a in args if a.startswith("EVAL_REV="))
        self.assertTrue(rev.startswith(f"EVAL_REV=template-{sha.stdout.strip()}+eval-"), rev)
        self.assertIn("EVAL_TEMPLATE=/template", args)
        files = (self.tmp / "template").read_text(encoding="utf-8").split()
        for rel in (
            "./templates/factory/tools/verify.sh",
            "./claude/guard/guard.py",
            "./claude/security/scan_secrets.py",
        ):
            self.assertIn(rel, files)
        self.assertFalse([f for f in files if f.startswith("./factory-eval")])  # the harness stays the working tree's
        host = next(a for a in args if a.endswith(":/template:ro")).removesuffix(":/template:ro")
        self.assertFalse(Path(host).exists())  # removed on exit

    def test_bad_arguments(self):
        for args in (["--template-ref", "no-such-rev"], ["--template-ref"], ["--sonnet"]):
            with self.subTest(args=args):
                self.assertNotEqual(self.eval(*args).returncode, 0)
                self.assertFalse((self.tmp / "calls").exists())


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
