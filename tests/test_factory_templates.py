"""Factory templates keep the invariants of docs/dark-factory.md.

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

T = Path(__file__).resolve().parent.parent / "templates" / "factory"
STAGES = ("orchestrator", "intake", "dev", "qa", "review")
AGENTS = STAGES + (
    "backlog-runner",
    "opencode-eval",
    "architect",
    "analyst",
    "devops",
    "security",
    "technical-writer",
    "ux-acceptance",
    "support",
)


def frontmatter(name: str) -> str:
    text = (T / ".claude" / "agents" / f"{name}.md").read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, name
    return m.group(1)


class FactoryTemplates(unittest.TestCase):
    def test_every_agent_bounded_and_cached(self):
        for s in AGENTS:
            with self.subTest(stage=s):
                fm = frontmatter(s)
                self.assertRegex(fm, r"(?m)^maxTurns: \d+$")
                self.assertRegex(fm, r"(?m)^  cacheTtl: 1h$")
                self.assertRegex(fm, r"(?m)^model: \w+$")

    def test_stages_preload_shared_skills(self):
        for s in ("intake", "dev", "qa", "review"):
            with self.subTest(stage=s):
                fm = frontmatter(s)
                self.assertIn("- pipeline-stage", fm)
                self.assertIn("- behavior-testing", fm)
                self.assertIn("- ub-mode", fm)

    def test_ub_mode_skill(self):
        skill = (T / ".claude" / "skills" / "ub-mode" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Premise", skill)
        self.assertIn("CRAP", skill)

    def test_dev_stop_gate(self):
        # Registered in settings.json: hooks in agent frontmatter do not run in an untrusted `claude -p`.
        self.assertNotIn("hooks:", frontmatter("dev"))
        settings = json.loads((T / ".claude" / "settings.json").read_text(encoding="utf-8"))
        (gate,) = settings["hooks"]["SubagentStop"]
        self.assertEqual(gate["matcher"], "dev")
        self.assertIn("dev-stop-verify.sh", gate["hooks"][0]["command"])
        self.assertEqual(gate["hooks"][0]["timeout"], 600)
        hook = (T / ".claude" / "hooks" / "dev-stop-verify.sh").read_text(encoding="utf-8")
        self.assertIn("tools/factory/red_evidence.py", hook)  # test-first gate (tests/test_red_evidence.py)
        self.assertIn("`Red:", (T / ".claude" / "agents" / "dev.md").read_text(encoding="utf-8"))
        self.assertIn("Red:", (T / ".claude" / "agents" / "review.md").read_text(encoding="utf-8"))
        self.assertIn("`Red:`", (T / ".claude" / "agents" / "orchestrator.md").read_text(encoding="utf-8"))

    def test_style_recycles_lower_effort_not_model(self):
        orchestrator = (T / ".claude" / "agents" / "orchestrator.md").read_text(encoding="utf-8")
        self.assertRegex(orchestrator, r"all `\[style\]` → dev with `effort: low`")
        for f in (T / ".claude").rglob("*.md"):
            with self.subTest(file=f.name):
                self.assertNotRegex(f.read_text(encoding="utf-8"), r"(?i)\bhaiku\b")

    def test_style_recycle_keeps_the_slices_red_proof(self):
        # dev has nothing to prove on a style fix (Stop gate exempts `Red: n/a -- ...`), but review blocks `n/a` for a
        # slice with behaviours: it gets the slice's earlier `Red:` line.
        orchestrator = (T / ".claude" / "agents" / "orchestrator.md").read_text(encoding="utf-8")
        self.assertIn("`Red: n/a -- style-only fix cycle`", orchestrator)
        self.assertIn("the slice's earlier `Red:` line", orchestrator)

    def test_guard_hook_timeout_survives_a_slow_start(self):
        for f in (T / ".claude" / "settings.json", T.parent.parent / "claude" / "settings.json"):
            hooks = json.loads(f.read_text(encoding="utf-8"))["hooks"]
            guards = [h for ev in hooks.values() for m in ev for h in m["hooks"] if "guard.sh" in h["command"]]
            with self.subTest(file=str(f)):
                self.assertEqual([h["timeout"] for h in guards], [30, 30])

    def test_full_gate_runs_once_in_the_orchestrator(self):
        agents = {s: (T / ".claude" / "agents" / f"{s}.md").read_text(encoding="utf-8") for s in STAGES}
        self.assertIn("run `tools/verify.sh all` in the worktree after all of them", agents["orchestrator"])
        for s in ("dev", "qa", "review"):
            with self.subTest(stage=s):
                self.assertNotRegex(agents[s], r"`tools/verify\.sh[^`]* all\b")
                self.assertNotIn("Last slice", agents[s])
        # The gate must be the last edit-free step: later edits void the stamp the merge reads.
        self.assertGreater(agents["orchestrator"].index("- Final gate, last"), agents["orchestrator"].index("-s Done"))

    def test_review_sees_uncommitted_work(self):
        # Stages never commit: `git diff main...HEAD` shows an empty change.
        review = (T / ".claude" / "agents" / "review.md").read_text(encoding="utf-8")
        self.assertNotIn("main...HEAD", review)
        self.assertIn("git diff --merge-base main", review)
        self.assertIn("git status --short", review)

    def test_effort_starts_at_medium(self):
        # Opus/Sonnet 5.6: medium is the default to start from; only large tasks raise dev.
        for s in ("intake", "dev", "qa", "review"):
            self.assertRegex(frontmatter(s), r"(?m)^effort: medium$")
        orchestrator = (T / ".claude" / "agents" / "orchestrator.md").read_text(encoding="utf-8")
        self.assertIn("Complexity `large` -> pass `effort: high`", orchestrator)

    def test_reports_never_drop_failures(self):
        stage = (T / ".claude" / "skills" / "pipeline-stage" / "SKILL.md").read_text(encoding="utf-8")
        style = (T / ".claude" / "output-styles" / "conversation-terse.md").read_text(encoding="utf-8")
        self.assertRegex(stage, r"never drop a FAIL/DEFER/ERROR line")
        self.assertIn("Never cut, even over the limit", style)
        for text in (stage, style):  # 5.6 follows "drop articles" literally and gets hard to read
            self.assertNotRegex(text, r"(?i)no articles|fragments, no|drop always")

    def test_least_privilege(self):
        tools = lambda s: re.search(r"(?m)^tools: (.*)$", frontmatter(s)).group(1)  # noqa: E731
        self.assertNotRegex(tools("review"), r"\b(Edit|Write)\b")
        self.assertNotRegex(tools("intake"), r"\bEdit\b")

    def test_stop_conditions_and_error_codes(self):
        skill = (T / ".claude" / "skills" / "pipeline-stage" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## Stop conditions", skill)
        for code in ("E001", "E002", "E003", "E004"):
            self.assertIn(code, skill)

    def test_deny_rules(self):
        deny = json.loads((T / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["deny"]
        for rule in ("Bash(git push --force*)", "Bash(git push * main*)", "Edit(**/.git/**)", "Read(**/.env)"):
            self.assertIn(rule, deny)

    def test_backlog_writes_only_in_orchestrator(self):
        self.assertIn("## Backlog", (T / ".claude" / "agents" / "orchestrator.md").read_text(encoding="utf-8"))
        for s in ("intake", "dev", "qa", "review"):
            with self.subTest(stage=s):
                body = (T / ".claude" / "agents" / f"{s}.md").read_text(encoding="utf-8")
                self.assertNotRegex(body, r"`backlog task (edit|create|archive)")
        self.assertTrue((T / "backlog" / "config.yml").is_file())

    def test_standalone_agents(self):
        for agent, skills in (
            ("architect", ("architecture-doc",)),
            ("analyst", ("requirements-analysis", "stakeholder-comms")),
            ("devops", ("delivery-ops", "reliability-ops")),
            ("security", ("threat-modeling", "security-audit")),
            ("factory-maintainer", ()),
            ("triage", ()),
            ("technical-writer", ("structured-docs",)),
            ("ux-acceptance", ("behavior-testing",)),
            ("support", ()),
        ):
            fm = frontmatter(agent)
            for sk in skills:
                with self.subTest(agent=agent, skill=sk):
                    self.assertIn(f"- {sk}", fm)
                    self.assertTrue((T / ".claude" / "skills" / sk / "SKILL.md").is_file())
            for s in ("orchestrator", "backlog-runner"):
                with self.subTest(agent=agent, dispatcher=s):
                    self.assertNotIn(agent, (T / ".claude" / "agents" / f"{s}.md").read_text(encoding="utf-8"))

    def test_limits_register(self):
        reg = (T / "docs/limits.md").read_text(encoding="utf-8")
        self.assertIn(
            "| Constant | Value | Dim | Boundary (enforced at) | Over limit | Defined in | Test | Task |", reg
        )
        verify = (T / "tools" / "verify.sh").read_text(encoding="utf-8")
        self.assertRegex(verify, r'ALL_STEPS="[^"]*\blimits\b')
        self.assertIn("tools/quality/limits_check.py", verify)
        for dim in ("latency", "throughput", "memory"):
            self.assertIn(dim, reg)
        for rel in (
            ".claude/agents/intake.md",
            ".claude/agents/dev.md",
            ".claude/agents/review.md",
            ".claude/skills/behavior-testing/SKILL.md",
            ".claude/skills/architecture-doc/SKILL.md",
        ):
            with self.subTest(file=rel):
                self.assertIn("docs/limits.md", (T / rel).read_text(encoding="utf-8"))

    def test_lessons_from_runs_kept(self):
        # Rules learned from real nightly runs: each one cost a red main or a rerun merge cycle.
        refine = (T / ".claude" / "agents" / "backlog-refinement.md").read_text(encoding="utf-8")
        testing = (T / ".claude" / "skills" / "behavior-testing" / "SKILL.md").read_text(encoding="utf-8")
        for rule, text in (
            ("hot spot >50% of milestone -> split config first", r"(?s)more than half.{0,200}hot spot.{0,300}per-item"),
            ("migration task text pins no revision number", r"(?s)[Mm]igration.{0,120}revision number"),
            ("short real-time deadline in tests", r"(?s)real-time deadline.{0,300}10x"),
            ("perf gate vs same-session baseline", r"(?s)same session.{0,300}median"),
            ("unchanged-snapshot scoped to before set", r"(?s)snapshot.{0,200}before"),
        ):
            with self.subTest(rule=rule):
                self.assertRegex(refine + testing, text)

    def test_intake_owns_design(self):
        self.assertIn("## Design", (T / ".claude" / "agents" / "intake.md").read_text(encoding="utf-8"))
        self.assertIn("## Design", (T / ".speckit" / "TEMPLATES.md").read_text(encoding="utf-8"))
        self.assertIn("## Follow-ups", (T / ".speckit" / "TEMPLATES.md").read_text(encoding="utf-8"))

    def test_worktree_from_local_head(self):
        settings = json.loads((T / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["worktree"]["baseRef"], "head")
        self.assertIn(
            "merge-base --is-ancestor main HEAD",
            (T / ".claude" / "agents" / "orchestrator.md").read_text(encoding="utf-8"),
        )

    def test_gitignore_keeps_cache_and_merge_clean(self):
        ignored = (T / ".gitignore").read_text(encoding="utf-8").split()
        for entry in (".verify-logs/", ".claude/worktrees/", ".claude/settings.local.json"):
            self.assertIn(entry, ignored)

    def test_backlog_runner_spawns_pipeline_and_refinement(self):
        self.assertRegex(
            frontmatter("backlog-runner"),
            r"(?m)^tools: Agent\(orchestrator, intake, dev, qa, review, backlog-refinement\),",
        )

    def test_opencode_export_clean(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "p"
            shutil.copytree(T, root)
            (root / "AGENTS.md").write_text("# P\n", encoding="utf-8")
            (root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")

            def run(*a):
                return subprocess.run(
                    [sys.executable, "-I", "tools/export-opencode.py", *a], cwd=root, capture_output=True, text=True
                )

            gen = run()
            self.assertEqual(gen.returncode, 0, gen.stderr)
            self.assertNotIn("warn:", gen.stderr)
            self.assertEqual(run("--check").returncode, 0)
            self.assertFalse((root / ".opencode" / "agents" / "opencode-eval.md").exists())

    def test_tree_stamp_never_certifies_a_changed_tree(self):
        git = shutil.which("git")
        if not git:
            self.skipTest("git missing")
        stamp = str(T / "tools" / "factory" / "tree_stamp.py")
        with tempfile.TemporaryDirectory() as d:
            run = lambda *a: subprocess.run(a, cwd=d, capture_output=True, text=True)  # noqa: E731
            run(git, "init", "-q", ".")
            (Path(d) / "f").write_text("x\n", encoding="utf-8")
            (Path(d) / ".gitignore").write_text(".verify-logs/\n", encoding="utf-8")
            st = lambda *a: run(sys.executable, "-I", stamp, *a, "--repo", d)  # noqa: E731
            self.assertEqual(st("begin").returncode, 0)
            self.assertEqual(st("commit", "--steps", "test").returncode, 0)
            self.assertEqual(st("missing").stdout.strip(), "crap,dry")
            (Path(d) / "f").write_text("y\n", encoding="utf-8")
            self.assertEqual(st("missing").stdout.strip(), "test,crap,dry")
            self.assertEqual(st("check", "--require", "test").returncode, 1)

    def test_stamp_skips_scoped_cache_hits(self):
        # A PASS cached on a narrowed scope_key proves nothing about paths outside the scope, so the
        # tree stamp must not list that step: the merge gate re-runs it instead of skipping it.
        bash, git = shutil.which("bash"), shutil.which("git")
        if not (bash and git):
            self.skipTest("bash or git missing")
        fill = {
            "<SLOT:limits-source dirs, e.g. src tests>": "src",
            "<SLOT:step-list, e.g. build | test>": "test",
            "<SLOT:paths, e.g. src tests .editorconfig>": "src",
            "<SLOT:error-line-regex, e.g. error|FAILED|Traceback>": "FAIL",
            "<SLOT:test-cmd>": "grep -q ok data/input",  # reads a path outside its scope
            "<SLOT:test-summary-regex>": "x",
            "<SLOT:source-and-test-path-regex>": "^src/",
            "pre-commit run --all-files": "true",
            "python3 tools/quality/limits_check.py": "true",
        }
        script = (T / "tools" / "verify.sh").read_text(encoding="utf-8")
        for k, v in fill.items():
            script = script.replace(k, v)
        script = re.sub(r"<SLOT:[^>]*>", "true", script)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel, text in {
                "tools/verify.sh": script,
                "tools/factory/tree_stamp.py": (T / "tools/factory/tree_stamp.py").read_text(encoding="utf-8"),
                ".gitignore": ".verify-logs/\n",
                "src/a.txt": "a\n",
                "data/input": "ok\n",
            }.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text, encoding="utf-8", newline="\n")
            env = {**os.environ, "PYTHON": sys.executable}
            run = lambda *a: subprocess.run(a, cwd=d, capture_output=True, text=True, env=env)  # noqa: E731
            run(git, "init", "-q", ".")

            def missing() -> str:
                return run(sys.executable, "-I", "tools/factory/tree_stamp.py", "missing").stdout.strip()

            first = run(bash, "tools/verify.sh", "all")
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            self.assertEqual(missing(), "")  # fresh run proves every step
            (root / "data/input").write_text("broken\n", encoding="utf-8", newline="\n")
            second = run(bash, "tools/verify.sh", "all")
            self.assertIn("PASS test (cached)", second.stdout)  # scope misses data/: the stale PASS is reused
            self.assertEqual(missing(), "test")  # ...but the stamp does not vouch for it
            run(bash, "tools/verify.sh", "all")
            self.assertEqual(missing(), "test")  # full-tree cache hits still count; scoped ones never do

    def test_terse_rules_point_to_shipped_files(self):
        # Generated AGENTS.md has no Communication section; pointers must name files the template ships.
        root = T.parent.parent
        files = [f for f in (T / ".claude").rglob("*.md")] + [root / "factory-eval" / "review_cases.py"]
        for f in files:
            with self.subTest(file=f.name):
                text = f.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"AGENTS\.md\)?\s*(> Communication|terse)|terse ultra \(AGENTS\.md")

    def test_lessons_writers_can_write(self):
        stage = (T / ".claude" / "skills" / "pipeline-stage" / "SKILL.md").read_text(encoding="utf-8")
        m = re.search(r"LESSONS\.md` = .*?append only .*?\(([a-z/-]+)\)", stage)
        self.assertTrue(m, "pipeline-stage names the LESSONS.md writers")
        for name in m.group(1).split("/"):
            with self.subTest(writer=name):
                tools = re.search(r"(?m)^tools: (.*)$", frontmatter(name)).group(1)
                self.assertRegex(tools, r"\b(Write|Edit)\b")

    def test_remote_hook_keeps_output_style_exceptions(self):
        settings = json.loads((T / ".claude" / "settings.json").read_text(encoding="utf-8"))
        cmd = settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
        for part in ("conversation-terse", "document", "security", "destructive"):
            self.assertIn(part, cmd.lower())
        self.assertNotRegex(cmd, r"(?i)hard rule")

    def test_prompts_use_calm_register(self):
        style = (T / ".claude" / "output-styles" / "conversation-terse.md").read_text(encoding="utf-8")
        self.assertNotIn("HARD RULE", style)
        self.assertNotIn("Violated every session", style)
        intake = (T / ".claude" / "agents" / "intake.md").read_text(encoding="utf-8")
        self.assertNotRegex(intake, r"≤\d+ (Read|extra calls|WebSearch)")

    def test_small_tasks_never_slice(self):
        # Eval runs split small tasks at ~8 behaviours one run and not the next; the split only added runs.
        intake = (T / ".claude" / "agents" / "intake.md").read_text(encoding="utf-8")
        templates = (T / ".speckit" / "TEMPLATES.md").read_text(encoding="utf-8")
        self.assertRegex(intake, r"`small` (always )?→ `Slices: S1 \(all\)`")
        self.assertIn("small: always S1 (all)", templates)

    def test_no_project_leftovers(self):
        # Concrete task IDs (the template uses <SLOT:task-prefix>) and private literals from the
        # gitignored .secret-denylist and .public-denylist (product names etc.) must not appear.
        root = T.parent.parent
        spec = importlib.util.spec_from_file_location("repo_scan_secrets", root / "tools" / "scan_secrets.py")
        scan_secrets = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scan_secrets)
        literals = scan_secrets.load_denylist() + scan_secrets.load_denylist(
            root / ".public-denylist", "PUBLIC_DENYLIST"
        )
        pats = [r"\b(?!SHA-|UTF-|ISO-|RFC-|CVE-|CWE-)[A-Z]{2,4}-\d{2,4}\b"]
        pats += [r"(?i)" + re.escape(x) for x in literals]
        for f in T.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                with self.subTest(file=f.name):
                    text = f.read_text(encoding="utf-8")
                    for pat in pats:
                        self.assertIsNone(re.search(pat, text), f"{f.relative_to(T)}: project leftover")


if __name__ == "__main__":
    unittest.main()
