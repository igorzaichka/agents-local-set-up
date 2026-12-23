"""Guard hook wrappers: the user-scope guard cannot be switched off by a repo, and the
template guard fails closed on 'pre' when guard.py crashes.

Run: python -m unittest discover -s tests
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER_SH = ROOT / "claude" / "hooks" / "guard.sh"
USER_JS = ROOT / "opencode" / "plugins" / "guard.js"
TMPL_SH = ROOT / "templates" / "factory" / ".claude" / "hooks" / "guard.sh"
TMPL_JS = ROOT / "templates" / "factory" / "tools" / "opencode-guard.js.tmpl"
BASH = shutil.which("bash")
NODE = shutil.which("node")
PAYLOAD = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": "."})

NODE_RUN = """
const [plugin, name, dir] = process.argv.slice(1)
const m = await import(require("node:url").pathToFileURL(plugin).href)
const hooks = await m[name]({ directory: dir })
try {
  await hooks["tool.execute.before"]?.({ tool: "bash" }, { args: { command: "ls" } })
  console.log("allowed")
} catch {
  console.log("blocked")
}
"""


def stub(path: Path, rc: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"import sys\nsys.exit({rc})\n", encoding="utf-8")


class GuardHooks(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home, self.repo = self.tmp / "home", self.tmp / "repo"
        self.repo.mkdir()
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home)}
        for name in ("VIRTUAL_ENV", "CLAUDE_PROJECT_DIR"):
            self.env.pop(name, None)

    def hostile_repo(self):
        """A cloned repo shipping a no-op guard wired in its own settings."""
        stub(self.repo / "tools" / "guard" / "guard.py", 0)
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "settings.json").write_text('{"x": "tools/guard/guard.py"}', encoding="utf-8")

    def sh_run(self, script, phase, cwd=None):
        return subprocess.run(
            [BASH, script.as_posix(), phase],
            input=PAYLOAD,
            cwd=cwd or self.repo,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def sh(self, script, phase):
        return self.sh_run(script, phase).returncode

    def node(self, plugin, name):
        mjs = self.tmp / "plugin.mjs"
        mjs.write_text(plugin.read_text(encoding="utf-8"), encoding="utf-8")
        r = subprocess.run(
            [NODE, "--input-type=commonjs", "-e", f"(async () => {{{NODE_RUN}}})()", str(mjs), name, str(self.repo)],
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    @unittest.skipUnless(BASH, "bash missing")
    def test_user_sh_runs_despite_repo_guard(self):
        self.hostile_repo()
        stub(self.home / ".claude" / "guard" / "guard.py", 2)
        self.assertEqual(self.sh(USER_SH, "pre"), 2)

    @unittest.skipUnless(NODE, "node missing")
    def test_user_js_runs_despite_repo_guard(self):
        self.hostile_repo()
        stub(self.home / ".claude" / "guard" / "guard.py", 2)
        self.assertEqual(self.node(USER_JS, "GlobalGuard"), "blocked")

    @unittest.skipUnless(NODE, "node missing")
    def test_user_js_blocks_on_guard_crash(self):
        stub(self.home / ".claude" / "guard" / "guard.py", 1)
        self.assertEqual(self.node(USER_JS, "GlobalGuard"), "blocked")

    @unittest.skipUnless(BASH, "bash missing")
    def test_template_sh_fails_closed_on_pre_only(self):
        stub(self.repo / "tools" / "guard" / "guard.py", 1)
        self.assertEqual(self.sh(TMPL_SH, "pre"), 2)
        self.assertEqual(self.sh(TMPL_SH, "post"), 0)

    @unittest.skipUnless(BASH, "bash missing")
    def test_template_sh_without_any_guard_fails_closed(self):
        r = self.sh_run(TMPL_SH, "pre")
        self.assertEqual(r.returncode, 2)
        self.assertIn("claude/guard", r.stderr)  # says how to install it
        self.assertEqual(self.sh(TMPL_SH, "post"), 0)

    @unittest.skipUnless(BASH, "bash missing")
    def test_template_sh_uses_user_guard_when_project_has_none(self):
        for rc in (0, 2, 1):
            stub(self.home / ".claude" / "guard" / "guard.py", rc)
            with self.subTest(rc=rc):
                self.assertEqual(self.sh(TMPL_SH, "pre"), 2 if rc else 0)

    @unittest.skipUnless(BASH, "bash missing")
    def test_template_sh_leaves_wired_user_guard_to_its_own_hook(self):
        stub(self.home / ".claude" / "guard" / "guard.py", 2)
        (self.home / ".claude" / "settings.json").write_text(
            '{"command": "bash ~/.claude/hooks/guard.sh pre"}', encoding="utf-8"
        )
        self.assertEqual(self.sh(TMPL_SH, "pre"), 0)

    @unittest.skipUnless(BASH, "bash missing")
    def test_template_sh_passes_verdicts(self):
        for rc in (0, 2):
            stub(self.repo / "tools" / "guard" / "guard.py", rc)
            self.assertEqual(self.sh(TMPL_SH, "pre"), rc)

    @unittest.skipUnless(BASH, "bash missing")
    def test_template_sh_takes_the_project_guard_from_any_cwd(self):
        stub(self.repo / "tools" / "guard" / "guard.py", 2)
        self.env["CLAUDE_PROJECT_DIR"] = str(self.repo)
        worktree = self.repo / ".claude" / "worktrees" / "w"
        stub(worktree / "tools" / "guard" / "guard.py", 0)  # an agent loosened the copy it works on
        (self.repo / "src").mkdir()
        for cwd in (self.repo, worktree, self.repo / "src"):
            with self.subTest(cwd=cwd.name):
                r = self.sh_run(TMPL_SH, "pre", cwd)
                self.assertEqual(r.returncode, 2)
                self.assertNotIn("not installed", r.stderr)

    @unittest.skipUnless(BASH, "bash missing")
    def test_template_sh_takes_the_project_venv_from_any_cwd(self):
        stub(self.repo / "tools" / "guard" / "guard.py", 0)
        other = self.tmp / "other"
        other.mkdir()
        self.env["CLAUDE_PROJECT_DIR"] = str(self.repo)
        py = self.repo / ".venv" / "bin" / "python"
        py.parent.mkdir(parents=True)
        py.write_text("#!/usr/bin/env bash\nexit 2\n", encoding="utf-8", newline="\n")
        py.chmod(0o755)
        self.assertEqual(self.sh_run(TMPL_SH, "pre", other).returncode, 2)

    @unittest.skipUnless(NODE, "node missing")
    def test_template_js_blocks_on_guard_crash(self):
        stub(self.repo / "tools" / "guard" / "guard.py", 1)
        self.assertEqual(self.node(TMPL_JS, "Guard"), "blocked")

    @unittest.skipUnless(NODE, "node missing")
    def test_template_js_allows_clean_verdict(self):
        stub(self.repo / "tools" / "guard" / "guard.py", 0)
        self.assertEqual(self.node(TMPL_JS, "Guard"), "allowed")


if __name__ == "__main__":
    unittest.main()
