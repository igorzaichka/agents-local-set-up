"""Guard command parsing: credential reads by any reader (G3), pushes that reach main without naming it (G2),
and the RTK wrapper never force-allowing a credential path.

Run: python -m unittest discover -s tests
"""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import git_env  # noqa: F401
from test_guard_global import guard
from test_rtk_wrap import rtk_wrap

GIT = shutil.which("git")

# Read-only commands that name a credential file: the guard blocks them, the RTK wrapper must not auto-allow them.
CREDENTIAL_READS = [
    "grep -r token ~/.aws/credentials",
    "grep . .env",
    "rg . ~/.config/gh/hosts.yml",
    "diff .env /dev/null",
    "sort ~/.netrc",
    "cut -d= -f2 config/.env.production",
    "ls && grep KEY .env",
    "cat a.txt | grep -f ~/.git-credentials",
    "grep -h '' ~/.ssh/id_ed25519",
    "grep -r --include=.env KEY .",
    "tail -n 5 certs/server.pem",
    "rtk grep . ~/.npmrc",
]


def pre(command: str, cwd: str = ".", tool: str = "Bash"):
    code, _, violations = guard.evaluate("pre", {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd})
    return code, {v.category for v in violations}


class CredentialReads(unittest.TestCase):
    def test_guard_blocks_every_reader(self):
        for cmd in [
            *CREDENTIAL_READS,
            "sed -n 1,5p .env",
            "awk -F= '{print $2}' .env",
            "strings ~/.docker/config.json",
            "cp ~/.aws/credentials /tmp/x",
            "cp .env copy.txt",
            "jq . ~/.codex/auth.json",
            "rtk read ~/.pypirc",
            'bash -c "grep . ~/.netrc"',
            'echo "$(grep KEY .env)"',
            "FOO=1 grep KEY .env",
            "grep -e KEY .env",
            "grep -A 3 KEY .env",
        ]:
            with self.subTest(cmd=cmd):
                code, cats = pre(cmd)
                self.assertEqual(code, 2)
                self.assertIn("G3", cats)

    def test_guard_blocks_powershell_readers(self):
        for cmd in ("Select-String KEY .env", r"Get-Content D:\home\.aws\credentials"):
            with self.subTest(cmd=cmd):
                self.assertEqual(pre(cmd, tool="PowerShell"), (2, {"G3"}))

    def test_guard_allows_text_that_only_mentions_a_credential_file(self):
        for cmd in [
            r"grep -n '\.env' .gitignore",
            "grep -rn .env README.md",
            "grep -A 3 '.env' README.md",
            "rg -n 'hosts.yml' docs",
            "rg -g '!.env' KEY src",
            "grep -r --exclude=.env KEY src",
            "grep KEY .env.example",
            "cp .env.example .env.local",
            "sed -n '/.env/p' README.md",
            "git commit -m 'docs: grep reads .env'",
            "diff src/env.py src/environment.py",
            "sort keys.txt",
            "grep -n key src/monkey.py",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(pre(cmd)[0], 0)

    def test_rtk_wrapper_does_not_auto_allow(self):
        for cmd in [
            *CREDENTIAL_READS,
            "cat .env",
            "cat .en*",
            "grep -r token ~",
            "grep -r token $HOME/",
            "rg token ~/.config",
            "cat $HOME/.config/gh/hosts.yml",
            "rg token /home/x/.local",  # secret-scan: allow
            "git show HEAD:.env",
            "ls | cat .env",
        ]:
            with self.subTest(cmd=cmd):
                self.assertFalse(rtk_wrap.read_only_command(cmd))

    def test_rtk_wrapper_still_allows_normal_reads(self):
        for cmd in ["grep -rn foo src", "cat .gitignore", "cat .env.example", "ls ~/.claude/projects", "ls .github"]:
            with self.subTest(cmd=cmd):
                self.assertTrue(rtk_wrap.read_only_command(cmd))


class EnvironmentDump(unittest.TestCase):
    def test_blocks(self):
        for cmd in [
            "env",
            "printenv",
            "env | sort",
            "env > out.txt",
            "env 2>/dev/null",
            "env -0",
            "env FOO=1",
            "sudo env",
            "ls && env",
            "{ env | sort; }",
            'echo "$(env)"',
            'bash -c "env | base64"',
            "docker exec api env",
            "docker compose exec -T api printenv | sort",
            "ssh host env",
            "ssh host 'env | sort'",
            "docker exec api bash -c 'env | sort'",
            "docker exec api sh -lc 'cat .env'",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(pre(cmd), (2, {"G3"}))

    def test_allows_env_as_text_or_launcher(self):
        for cmd in [
            "grep -E 'hook|env|model' notes.md",
            "cp .env.example .env",
            "printenv PATH",
            "env FOO=1 python -m unittest",
            "env -u VIRTUAL_ENV uv run pytest",
            "python -m venv env",
            "which env",
            "grep KEY a.txt > server.key",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(pre(cmd)[0], 0)


@unittest.skipUnless(GIT, "git missing")
class PushReachesMain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        remote = Path(cls.tmp) / "remote.git"
        cls.main, cls.feature = str(Path(cls.tmp) / "repo"), str(Path(cls.tmp) / "wt")
        cls.git(cls.tmp, "init", "-q", "--bare", str(remote))
        cls.git(cls.tmp, "init", "-q", "-b", "main", cls.main)
        cls.git(cls.main, "commit", "-q", "--allow-empty", "-m", "init")
        cls.git(cls.main, "remote", "add", "origin", str(remote))
        cls.git(cls.main, "push", "-q", "-u", "origin", "main")
        # Like a worktree created from origin/main: branch `feature` tracks origin/main.
        cls.git(cls.main, "worktree", "add", "-q", "--track", "-b", "feature", cls.feature, "origin/main")

    @staticmethod
    def git(cwd, *args):
        ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run([GIT, *ident, *args], cwd=cwd, check=True, capture_output=True)

    def check(self, cwd, blocked, allowed):
        for cmd in blocked:
            with self.subTest(blocked=cmd):
                code, cats = pre(cmd, cwd)
                self.assertEqual(code, 2)
                self.assertIn("G2", cats)
        for cmd in allowed:
            with self.subTest(allowed=cmd):
                self.assertEqual(pre(cmd, cwd)[0], 0)

    def test_on_main(self):
        self.check(
            self.main,
            blocked=[
                "git push",
                "rtk git push",
                "git push origin",
                "git push origin HEAD",
                "git push -u origin @",
                "git -c color.ui=never push",
                "git status && git push",
                "for i in 1 2; do git push && break; done",
                "env -i git push",
                'bash -c "git push"',
                "git switch -c feat && git switch main && git push",
            ],
            allowed=[
                "git push origin HEAD:feature",
                "git push origin feature",
                "git push --tags",
                "git push origin v1.0.0",
                "git switch -c feat && git push -u origin HEAD",
                "git checkout -b feat origin/main && git push",
                "git stash push -- src/a.py",
                f"git -C {Path(self.feature).as_posix()} push",
                f"cd {Path(self.feature).as_posix()} && git push",
                "echo git push",
            ],
        )

    def test_on_feature(self):
        self.check(
            self.feature,
            blocked=[
                "git push --all",
                "git push --mirror origin",
                "git push origin :",
                "git push origin 'refs/heads/*'",
                "git push origin HEAD:refs/heads/main",
                "git -c push.default=upstream push",
                "git -c push.default=matching push",
                "git -c x.y=z push origin main",
                "git -C . push origin main",
                "git checkout main && git push",
                f"git -C {Path(self.main).as_posix()} push",
                f"cd {Path(self.main).as_posix()} && git push",
            ],
            allowed=["git push", "git push origin HEAD", "git push -u origin feature"],
        )

    def test_upstream_push_default_from_config(self):
        self.git(self.feature, "config", "push.default", "upstream")
        self.addCleanup(self.git, self.feature, "config", "--unset", "push.default")
        self.check(self.feature, blocked=["git push"], allowed=["git push origin HEAD"])

    def test_unknown_branch_is_blocked(self):
        self.check(self.tmp, blocked=["git push"], allowed=["git push origin feature"])

    def test_force_push_with_global_options(self):
        code, cats = pre("git -C . push --force origin feature", self.feature)
        self.assertEqual(code, 2)
        self.assertIn("G1", cats)


if __name__ == "__main__":
    unittest.main()
