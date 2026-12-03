"""Codex support is an opt-in project export of the Claude factory."""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import git_env  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "templates/factory"


class CodexExport(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"
        shutil.copytree(TEMPLATE, self.root)
        (self.root / "AGENTS.md").write_text("# Project\n\nKeep existing rules.\n", encoding="utf-8")
        (self.root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")

    def run_export(self, *args):
        return subprocess.run(
            [sys.executable, "-I", "tools/export-codex.py", *args], cwd=self.root, capture_output=True, text=True
        )

    def test_exports_source_roles_skills_commands_and_hooks_idempotently(self):
        source = self.root / ".claude/agents/review.md"
        source.write_text(
            source.read_text(encoding="utf-8") + "\nCheck project-specific review evidence. Unicode: \U0001f680\n",
            encoding="utf-8",
        )
        before = (self.root / "CLAUDE.md").read_bytes()
        result = self.run_export()
        self.assertEqual(result.returncode, 0, result.stderr)
        role = tomllib.loads((self.root / ".codex/agents/review.toml").read_text(encoding="utf-8"))
        self.assertEqual(role["name"], "review")
        self.assertEqual(role["model"], "gpt-6.1-sol")
        self.assertIn("Check project-specific review evidence.", role["developer_instructions"])
        self.assertIn("\U0001f680", role["developer_instructions"])
        self.assertIn("codex-pipeline-stage", role["developer_instructions"])
        self.assertTrue((self.root / ".agents/skills/codex-dark-factory/SKILL.md").is_file())
        self.assertTrue((self.root / ".agents/skills/codex-merge-worktree/SKILL.md").is_file())
        self.assertTrue((self.root / ".codex/hooks/factory.py").is_file())
        self.assertTrue((self.root / ".codex/worker.py").is_file())
        self.assertEqual((self.root / "CLAUDE.md").read_bytes(), before)
        self.assertEqual(self.run_export("--check").returncode, 0)
        source.write_text(source.read_text(encoding="utf-8") + "\nNew source rule.\n", encoding="utf-8")
        self.assertEqual(self.run_export("--check").returncode, 1)

    def test_preview_writes_nothing_and_out_keeps_sources_separate(self):
        self.assertEqual(self.run_export("--dry-run").returncode, 0)
        self.assertEqual(self.run_export("--check").returncode, 1)
        self.assertFalse((self.root / ".codex").exists())
        self.assertFalse((self.root / ".agents").exists())
        out = Path(self.temp.name) / "output"
        result = self.run_export("--out", str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((out / ".codex/agents/dev.toml").is_file())
        self.assertIn("Keep existing rules.", (out / "AGENTS.md").read_text())
        self.assertFalse((self.root / ".codex").exists())

    def test_preserves_user_config_hooks_and_other_exporter_skills(self):
        config = self.root / ".codex"
        config.mkdir()
        (config / "config.toml").write_text('approval_policy = "never"\n', encoding="utf-8")
        (config / "factory.json").write_text('{"verify": ["custom-check"]}\n', encoding="utf-8")
        hooks = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "user-hook"}]}]}}
        (config / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")
        shared = self.root / ".agents/skills/pipeline-stage/SKILL.md"
        shared.parent.mkdir(parents=True)
        shared.write_text("OpenCode-owned skill\n", encoding="utf-8")
        self.assertEqual(self.run_export().returncode, 0)
        self.assertEqual((config / "config.toml").read_text(), 'approval_policy = "never"\n')
        self.assertEqual(json.loads((config / "factory.json").read_text())["verify"], ["custom-check"])
        merged = json.loads((config / "hooks.json").read_text())
        self.assertEqual(merged["hooks"]["Stop"][0], hooks["hooks"]["Stop"][0])
        self.assertEqual(shared.read_text(), "OpenCode-owned skill\n")
        self.assertEqual(self.run_export("--check").returncode, 0)

    def test_stale_managed_output_removed_but_manual_files_survive(self):
        self.assertEqual(self.run_export().returncode, 0)
        manual = self.root / ".codex/agents/manual.toml"
        manual.write_text('name = "manual"\n', encoding="utf-8")
        (self.root / ".claude/agents/security.md").unlink()
        self.assertEqual(self.run_export("--check").returncode, 1)
        self.assertEqual(self.run_export().returncode, 0)
        self.assertFalse((self.root / ".codex/agents/security.toml").exists())
        self.assertTrue(manual.is_file())

    def test_refuses_unmanaged_collision_before_writing(self):
        role = self.root / ".codex/agents/review.toml"
        role.parent.mkdir(parents=True)
        role.write_text('name = "my_review"\n', encoding="utf-8")
        result = self.run_export()
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("unmanaged", result.stderr)
        self.assertEqual(role.read_text(), 'name = "my_review"\n')
        self.assertFalse((self.root / ".agents").exists())

    def test_shared_skill_assets_remain_binary_safe(self):
        asset = self.root / ".claude/skills/behavior-testing/fixture.bin"
        asset.write_bytes(b"\x00\xff\x80\n")
        self.assertEqual(self.run_export().returncode, 0)
        copied = self.root / ".agents/skills/codex-behavior-testing/fixture.bin"
        self.assertEqual(copied.read_bytes(), asset.read_bytes())
        asset.unlink()
        self.assertEqual(self.run_export().returncode, 0)
        self.assertFalse(copied.exists())

    def test_claude_instructions_are_imported_and_refreshed_without_touching_manual_rules(self):
        claude = self.root / "CLAUDE.md"
        claude.write_text("# Project\n\nUse project-specific conventions.\n", encoding="utf-8")
        self.assertEqual(self.run_export().returncode, 0)
        agents = self.root / "AGENTS.md"
        self.assertIn("Keep existing rules.", agents.read_text())
        self.assertIn("Use project-specific conventions.", agents.read_text())
        claude.write_text("@AGENTS.md\n", encoding="utf-8")
        self.assertEqual(self.run_export().returncode, 0)
        self.assertIn("Keep existing rules.", agents.read_text())
        self.assertNotIn("Use project-specific conventions.", agents.read_text())

    def test_generated_hooks_work_from_subdirectories_and_worker_enforces_read_only(self):
        self.assertEqual(self.run_export().returncode, 0)

        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, capture_output=True, check=True)

        git("init")
        identity = "user.email=test@example.invalid"  # secret-scan: allow -- synthetic test identity
        git("-c", "user.name=Test", "-c", identity, "commit", "--allow-empty", "-m", "init")
        git("branch", "-M", "main")
        git("checkout", "-b", "feature")
        nested = self.root / "nested"
        nested.mkdir()
        hooks = json.loads((self.root / ".codex/hooks.json").read_text())
        command = hooks["hooks"]["Stop"][-1]["hooks"][0]["command"]
        event = {"hook_event_name": "Stop", "cwd": str(nested), "agent_type": "dev", "stop_hook_active": True}
        result = subprocess.run(
            command, shell=True, cwd=nested, input=json.dumps(event), capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {})
        spec = importlib.util.spec_from_file_location("generated_worker", self.root / ".codex/worker.py")
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        output = self.root / ".speckit/task/review.md"
        with patch.object(worker.shutil, "which", return_value="codex"):
            argv = worker.command("review", self.root, output)
        self.assertIn('approval_policy="never"', argv)
        self.assertEqual(argv[argv.index("-s") + 1], "read-only")
        self.assertIn("gpt-6.1-sol", argv)
        self.assertFalse("-p" in argv, "factory must not require global profiles")
        developer = next(value for value in argv if value.startswith("developer_instructions="))
        self.assertIn("This CLI session is read-only", developer)
        git("checkout", "main")
        with self.assertRaisesRegex(ValueError, "non-default-branch"):
            worker.command("review", self.root, output)


class GeneralCodexSetup(unittest.TestCase):
    def test_install_excludes_factory_and_removes_only_old_managed_hook_handlers(self):
        spec = importlib.util.spec_from_file_location("codex_install", ROOT / "codex/install.py")
        install = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(install)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            (target / "config.toml").write_text('approval_policy = "never"\n', encoding="utf-8")
            old = {
                "hooks": {
                    "Stop": [
                        {
                            "matcher": "*",
                            "hooks": [
                                {"type": "command", "command": 'python "old/hooks/lifecycle.py"'},
                                {"type": "command", "command": "user-stop-hook"},
                            ],
                        }
                    ]
                }
            }
            (target / "hooks.json").write_text(json.dumps(old), encoding="utf-8")
            install.install(ROOT / "codex", target)
            paths = [
                p.relative_to(target).as_posix()
                for p in target.rglob("*")
                if p.is_file() and "setup-backups" not in p.parts
            ]
            self.assertFalse(
                any(
                    "factory" in p.lower()
                    or p.startswith(("agents/", "skills/"))
                    or p in ("worker.py", "backlog.config.toml", "hooks/lifecycle.py")
                    for p in paths
                ),
                paths,
            )
            hooks = json.loads((target / "hooks.json").read_text())
            self.assertEqual(
                hooks["hooks"]["Stop"], [{"matcher": "*", "hooks": [{"type": "command", "command": "user-stop-hook"}]}]
            )
            self.assertIn("UserPromptSubmit", hooks["hooks"])
            self.assertEqual(tomllib.loads((target / "config.toml").read_text())["approval_policy"], "never")


if __name__ == "__main__":
    unittest.main()
