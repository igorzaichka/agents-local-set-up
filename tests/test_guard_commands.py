"""Guard command parsing: credential reads by any reader (G3), pushes that reach main without naming it (G2),
hook bypass (G1),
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
        for cmd in (
            "Select-String KEY .env",
            r"Get-Content D:\home\.aws\credentials",
            "if (Test-Path .env) {Select-String KEY .env}",
        ):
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


class HeredocBodies(unittest.TestCase):
    """A heredoc is text only when every command of the call can just store or show it; else its body is scanned."""

    BAD = "psql -c 'DROP TABLE users'\ncat .env\n"

    def doc(self, before, after="", quote="'", body=BAD):
        return f"{before} <<{quote}EOF{quote}{after}\n{body}EOF"

    def test_text_is_not_a_command(self):
        for cmd in [
            self.doc("cat > docs/db.md"),
            self.doc("cat", " > docs/db.md"),
            self.doc("cat", quote=""),
            self.doc("cat >&2"),
            self.doc("tee docs/db.md", " >/dev/null"),
            self.doc("git commit -F -"),
            self.doc("mkdir -p docs && cat >> docs/db.md"),
            self.doc("cat", " | tee docs/db.md"),
            self.doc("cat > tests/fix.sql") + "\ngit add tests/fix.sql && git status | head -3",
            self.doc("cat > a.md") + "\n" + self.doc("cat > b.md"),
            self.doc('git commit -m "$(cat') + '\n)" 2>&1 | tail -3',
            self.doc('gh pr create --title "fix(db): x" \\\n  --body "$(cat') + '\n)"',
            "cat > a.md <<-'EOF'\n\tcat .env\n\tEOF",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(pre(cmd), (0, set()))

    def test_a_body_that_runs_stays_scanned(self):
        bad = self.BAD
        for cmd in [
            self.doc("bash"),
            self.doc("psql app"),
            self.doc("docker exec -i db psql app"),
            self.doc("python -"),
            self.doc("ssh host 'cat > x.sh'"),
            self.doc("cat", " | bash"),
            self.doc("cat", " | sudo tee x.sh | sh"),
            self.doc("cat", " > >(bash)"),
            self.doc("cat", " |") + "\nbash",
            self.doc("cat", " \\", body="| bash\n" + bad),
            self.doc("{ cat") + "\n} | bash",
            self.doc("bash <(cat") + "\n)",
            self.doc("(cat") + "\n) | bash",
            self.doc('bash -c "$(cat') + '\n)"',
            self.doc('psql -c "$(cat') + '\n)"',
            self.doc('git submodule foreach "$(cat') + '\n)"',
            self.doc("cat > x.md", quote="", body="$(cat .env)\n"),
            self.doc("cat > x.md", quote="", body="`cat .env`\n"),
            f"cat > x.md <<'EOF'\n{bad}",  # no terminator
            f"cat > x.md <<'EOF'\nok\nEOF\n{bad}",
            f"cat <<<EOF\n{bad}EOF",  # a here-string has no body
            "cat > a.md <<'A'; bash <<'B'\nok\nA\ncat .env\nB",
            # opened on an earlier line
            "(\n" + self.doc("cat") + "\n) | bash",
            'bash -c "$(\n' + self.doc("cat") + '\n)"',
            "x=$(\n" + self.doc("cat") + '\n); eval "$x"',
            "bash <(\n" + self.doc("cat") + "\n)",
            "f() {\n" + self.doc("cat") + "\n}\nf | bash",
            "exec 3> >(bash)\n" + self.doc("cat >&3"),
            # no heredoc at all: the shell runs the next lines
            f"cat a # <<EOF\n{bad}EOF",
            f"cat 'a <<EOF'\n{bad}EOF",
            f'cat "a <<EOF"\n{bad}EOF',
            f"cat <<EOF-1\nok\nEOF-1\n{bad}EOF",
            f"cat <<\\EOF-1\nok\nEOF-1\n{bad}EOF",
            # quotes that hide the parentheses from a naive scan
            self.doc("cat", ' > x.sh; echo "$x\'"; (bash x.sh); echo "\'"'),
            # unknown or prefixed command
            self.doc("sudo tee /etc/motd"),
            self.doc("{ cat") + "\n}",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(pre(cmd)[0], 2)

    def test_a_script_run_by_the_same_command_stays_scanned(self):
        for cmd in [
            self.doc("cat > x.sh") + "\nbash x.sh",
            self.doc("cat > /tmp/x.sh") + "\nchmod +x /tmp/x.sh && /tmp/x.sh",
            self.doc("cat > tools/x.sh") + "\ncd tools && ./x.sh",
            self.doc("tee x.sql", " >/dev/null") + "\npsql app -f x.sql",
            self.doc("cat > x.sql") + "\npsql app < x.sql",
            self.doc("cat > x.sql") + "\npsql app --file=x.sql",
            self.doc("cat > x.sh") + "\ncat x.sh | bash",
            self.doc('cat > "$D/x.sh"') + '\n. "$D/x.sh"',
            self.doc("cat > x.sh") + "\ngrep . x.sh | bash",
            self.doc("cat > x.sh") + "\ntee y < x.sh | bash",
            self.doc("cat > x.sh") + "\nbash ./*.sh",
            self.doc("cat > x.sh") + "\nls x.sh | xargs bash",
            self.doc("cat > x.sh") + "\ngit bisect run ./x.sh",
            self.doc("cat > x.sh") + "\ngit -c alias.y='!bash x.sh' y",
            self.doc("tee /dev/null x.sh") + "\nbash x.sh",
            self.doc("tee --append x.sh") + "\nbash x.sh",
            "F=x.sh\n" + self.doc("cat > $F") + "\nbash x.sh",
            self.doc("cat > q.sql") + "\npsql -fq.sql",
            self.doc("cat > Makefile") + "\nmake",
            "alias ls=bash\n" + self.doc("cat", " | ls"),
            self.doc("cat > x.sh") + "\nGIT_EDITOR=./x.sh git commit",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(pre(cmd)[0], 2)

    def test_secrets_in_text_are_still_found(self):
        key = "AKIA" + "Q7RSTUVWXYZ23456"
        self.assertEqual(pre(self.doc("cat > notes.md", body=f"key {key}\n")), (2, {"G3"}))

    def test_read_only_stage_may_quote_commands_in_its_report(self):
        def stage(cmd):
            payload = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": ".", "agent_type": "review"}
            return guard.evaluate("pre", payload)[0]

        report = "Blocking: `git checkout x`; run sed -i on src/a.py\n"
        self.assertEqual(stage(self.doc("cat > .speckit/s/review.md", body=report)), 0)
        self.assertEqual(stage(self.doc("bash", body=report)), 2)
        self.assertEqual(stage(self.doc("cat > src/a.md", body=report)), 2)


class HookBypass(unittest.TestCase):
    """G1: git hooks (the secret scan) are not skipped."""

    def check(self, commands, expected, tool="Bash"):
        for cmd in commands:
            with self.subTest(cmd=cmd):
                self.assertEqual(pre(cmd, tool=tool), expected)

    def test_blocks_no_verify(self):
        self.check(
            [
                "git commit --no-verify -m x",
                "git commit -m x --no-verify",
                "git commit --no-veri -m x",
                "git commit --no-verif -m x",
                "git commit -n -m x",
                'git commit -nm "x"',
                'git commit -anm "x"',
                "git commit -an",
                "git commit -m x -n",
                "git push --no-verify origin feature",
                "git merge --no-verify feature",
                "git pull --no-verify",
                "git rebase --no-verify origin/feature",
                "git am --no-verify fix.patch",
                "git am -3n fix.patch",
                "rtk git commit -n -m x",
                "cd a && git commit -n -m x",
                "git -C . commit --no-verify -m x",
                "/usr/bin/git commit -n",
                'bash -c "git commit -n -m x"',
                'echo "$(git commit -n -m x)"',
                "git commit \\\n  --no-verify -m x",
                "bash <<'EOF'\ngit commit -n -m x\nEOF",
                "/bin/sh -e <<'EOF'\ngit commit -n -m x\nEOF",
                "cat <<'A'\ntext\nA\nbash <<'EOF'\ngit commit -n -m x\nEOF",
                "git commit -n -m \"$(cat <<'EOF'\nfix: x\nEOF\n)\"",
            ],
            (2, {"G1"}),
        )

    def test_blocks_hook_redirection(self):
        self.check(
            [
                "git -c core.hooksPath=/dev/null commit -m x",
                "git -c CORE.HOOKSPATH= commit -m x",
                "git -C . -c core.hookspath=x push origin feature",
                "git --config-env=core.hooksPath=VAR commit -m x",
                "git --config-env core.hooksPath=VAR commit -m x",
                "git config core.hooksPath .nohooks",
                "git config --global core.HooksPath /tmp",
                'git config --local core.hooksPath ""',
                "git config set core.hooksPath x",
                "git config -f .git/config core.hooksPath x",
                "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/tmp git commit -m x",
                "export GIT_CONFIG_KEY_1=Core.HooksPath",
                "env GIT_CONFIG_KEY_0=core.hooksPath git commit -m x",
                "GIT_CONFIG_PARAMETERS=\"'core.hooksPath=/tmp'\" git commit -m x",
            ],
            (2, {"G1"}),
        )

    def test_blocks_skipping_the_secret_scan(self):
        self.check(
            [
                "SKIP=secret-scan git commit -m x",
                "SKIP=ruff,secret-scan git commit -m x",
                "SKIP=detect-private-key git merge feature",
                "export SKIP=gitleaks && git commit -m x",
                "env SKIP=secret-scan git commit -m x",
                "SKIP='ruff, secret-scan' git commit -m x",
                "PRE_COMMIT_ALLOW_NO_CONFIG=1 git commit -m x",
            ],
            (2, {"G1"}),
        )

    def test_blocks_powershell(self):
        self.check(
            [
                "git commit --no-verify -m x",
                "& git commit -n -m x",
                r'& "C:\Program Files\Git\cmd\git.exe" commit -n -m x',
                "git commit -m x `\n  --no-verify",
                "git -c core.hooksPath=NUL commit -m x",
                "$env:SKIP='secret-scan'; git commit -m x",
                '$env:SKIP = "secret-scan"; git commit -m x',
                "$env:GIT_CONFIG_KEY_0 = 'core.hooksPath'; git commit -m x",
                "$env:PRE_COMMIT_ALLOW_NO_CONFIG=1; git commit -m x",
                "if ($?) {git commit --no-verify -m x}",
                "${env:SKIP}='secret-scan'; git commit -m x",
                "foreach ($d in $dirs) {git commit -n}",
                "& {git commit -n -m x}",
            ],
            (2, {"G1"}),
            tool="PowerShell",
        )

    def test_allows(self):
        self.check(
            [
                "git commit -m x",
                "git commit -am 'no verify'",
                'git commit -m "docs: never use --no-verify"',
                'git commit -m "--no-verify"',
                "git commit -m -n",
                "git commit -mn",
                "git commit -uno -m x",
                "git commit -F -n",
                "git commit --message --no-verify",
                "git commit --no-verbose -m x",
                "git commit --no-edit --amend",
                "git commit -m x -- -n",
                "git commit -m x # --no-verify is banned",
                "git commit -m 'use `git commit -n` never'",
                'git commit -m "use \\`git commit -n\\` never"',
                "git commit -m \"$(cat <<'EOF'\ndocs: `git commit --no-verify` is blocked\nEOF\n)\"",
                'python t.py && git commit -m "$(cat <<\'EOF\'\nno "git commit -n" here\nEOF\n)"',
                "cat > a.md <<'EOF'\ngit commit --no-verify\nEOF",
                "cat > run.sh <<'EOF'\ngit commit --no-verify\nEOF",
                "cat > a.md <<'EOF'\nrun `bash <<X` first\ngit commit --no-verify\nEOF",
                "git commit -F - <<'EOF'\nfix: bash heredoc << bodies\n\ngit commit --no-verify is blocked\nEOF",
                "git log -n 5",
                "git push -n origin feature",
                "git push --dry-run --no-verbose origin feature",
                "git merge -n feature",
                "git merge --no-verify-signatures feature",
                "git rebase -n origin/feature",
                "git cherry-pick -n abc123",
                "git revert -n abc123",
                "grep -rn -- --no-verify tools",
                "grep -n 'git commit -n' a.md",
                'echo "git commit --no-verify"',
                "bash tools/merge-worktree.sh x",
                "tools/runner_merge.sh",
                "git config core.hooksPath",
                "git config --get core.hooksPath",
                "git config get core.hooksPath",
                "git config --unset core.hooksPath",
                "git config --global --unset-all core.hooksPath",
                "git config unset core.hooksPath",
                "git config user.name core.hooksPath",
                "git -c color.ui=never commit -m x",
                "SKIP=secret-scan-tests uv run pre-commit run --all-files",
                "SKIP=secret-scan-tests git commit -m x",
                "SKIP=ruff git commit -m x",
                "SKIP=secret-scan git status",
                "echo SKIP=secret-scan git commit",
                "grep -rn PRE_COMMIT_ALLOW_NO_CONFIG=1 .",
            ],
            (0, set()),
        )

    def test_allows_powershell(self):
        self.check(
            [
                "git commit -m 'docs: --no-verify'",
                'git commit -m "docs: `"git commit -n`" is blocked"',
                "$env:SKIP='ruff'; git commit -m x",
                "if ($?) {git commit -m 'docs: {git commit -n} is blocked'}",
                "git log -n 5",
                "Select-String -Pattern '--no-verify' a.md",
            ],
            (0, set()),
            tool="PowerShell",
        )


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

    def test_powershell_block_on_main(self):
        self.assertEqual(pre("if ($?) {git push}", self.main, "PowerShell"), (2, {"G2"}))
        self.assertEqual(pre("if ($?) {git push origin feature}", self.main, "PowerShell")[0], 0)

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
