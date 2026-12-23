"""Container launcher of the factory template (templates/factory/tools/sandbox): run.sh, fetch.sh, entry.sh.

No real Docker: a stub `docker` on PATH records its arguments and serves canned answers (and a real git bundle for
fetch). The git side runs for real in temp repos. The image itself is checked in the real-Docker walk (see README).
Speed: the host repo and the sandbox clone are built once per module and copied per test; scenarios several tests only
read (one model run, one fetch) run once per class.

Run: python -m unittest discover -s tests
"""

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import git_env  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "templates" / "factory"
S = T / "tools" / "sandbox"
BASH, GIT = shutil.which("bash"), shutil.which("git")
TOKEN = "tok-SECRET-4242"  # secret-scan: allow -- fake value
IDENT = {f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@example.com"))}
GATE_CHANGED = 6
STUB = r"""#!/usr/bin/env bash
d="$STUB_DIR"
{ printf 'MSYS=%s\x1f' "${MSYS_NO_PATHCONV:-}"; printf '%s\x1f' "$@"; printf '\x1e'; } >> "$d/calls"
sub=""; prev=""
for a in "$@"; do [ "$prev" = sandbox-entry ] && sub=$a; prev=$a; done
rc() { r=0; [ -e "$d/rc.$1" ] && read -r r < "$d/rc.$1"; }  # builtins only: a fork costs ~40 ms on Windows
case "$1" in
  info) [ -e "$d/no-daemon" ] && exit 1; exit 0 ;;
  ps) # the Nth call answers ps.out.N when that file exists, else ps.out
      n=0; [ -e "$d/ps.n" ] && read -r n < "$d/ps.n"; n=$((n + 1)); echo "$n" > "$d/ps.n"
      if [ -e "$d/ps.out.$n" ]; then cat "$d/ps.out.$n"; elif [ -e "$d/ps.out" ]; then cat "$d/ps.out"; fi; exit 0 ;;
  volume) [ "$2" = inspect ] && [ -e "$d/no-volume" ] && exit 1; exit 0 ;;
  image) [ "$2" = inspect ] && [ -e "$d/no-image" ] && exit 1; exit 0 ;;
  build) [ -e "$d/build-fails" ] && { printf 'step 1\nbuild boom\n' >&2; exit 1; }; exit 0 ;;
  exec) case " $* " in *" cat "*) cat "$d/access.log" 2>/dev/null ;; esac; exit 0 ;;
  run)
    case "$sub" in
      sync) cat > "$d/sync.stdin"; rc sync; [ "$r" != 0 ] && echo "stub: sync refused" >&2; exit "$r" ;;
      bundle) cat "$d/bundle"; exit 0 ;;
      status) cat "$d/status.out" 2>/dev/null; exit 0 ;;
      *) echo "stub:$sub"
         # Ctrl-C: SIGINT to the script that started us (our parent is the subshell of its background `docker run`).
         [ -e "$d/interrupt" ] && { kill -INT "$(awk '{print $4}' "/proc/$PPID/stat")"; sleep 1; }
         rc "$sub"; exit "$r" ;;
    esac ;;
esac
exit 0
"""
PROTO = None  # temp dir holding the prepared host repo `proj` and its sandbox clone `sb`


def rmtree(path):
    """rmtree that also removes git's read-only object files on Windows."""

    def force(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    shutil.rmtree(path, **({"onexc": force} if sys.version_info >= (3, 12) else {"onerror": force}))


def git(cwd, *args):
    r = subprocess.run([GIT, *args], cwd=cwd, env={**os.environ, **IDENT}, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def setUpModule():
    global PROTO
    if not (BASH and GIT):
        return
    PROTO = Path(tempfile.mkdtemp())
    repo, sb = PROTO / "proj", PROTO / "sb"
    git(PROTO, "init", "-q", "--template=", "-b", "main", str(repo))
    git(repo, "config", "user.name", "Host User")
    git(repo, "config", "user.email", "host@example.com")
    write(repo, ".gitignore", ".env\n")
    write(repo, "src/app.py", "x = 1\n")
    write(repo, "tools/verify.sh", "exit 0\n")
    write(repo, "tools/quality/baseline/crap.txt", "fn_a 12\nfn_b 15\n")
    write(repo, "tools/quality/baseline/dry.txt", "d1\n")
    write(repo, "tools/guard/guard.py", "# guard\n")
    shutil.copy(T / "tools" / "merge-worktree.sh", repo / "tools" / "merge-worktree.sh")
    shutil.copytree(S, repo / "tools" / "sandbox", ignore=shutil.ignore_patterns("README.md"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    git(PROTO, "clone", "-q", "--template=", str(repo), str(sb))
    git(sb, "config", "user.name", "Agent")
    git(sb, "config", "user.email", "agent@example.com")


def tearDownModule():
    if PROTO:
        rmtree(PROTO)


def sh(*args, cwd, env, stdin=None):
    return subprocess.run([BASH, *args], cwd=cwd, env=env, capture_output=True, text=True, input=stdin, timeout=180)


def values(args, flag):
    return [args[i + 1] for i, a in enumerate(args[:-1]) if a == flag]


@unittest.skipUnless(BASH and GIT, "bash or git missing")
class Base(unittest.TestCase):
    _calls = None  # a test reading a cached scenario sets this to that scenario's calls

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree, self.tmp)
        self.stub = self.tmp / "stub"
        self.stub.mkdir()
        (self.stub / "docker").write_text(STUB, encoding="utf-8", newline="\n")
        self.env = {
            **os.environ,
            **IDENT,
            "STUB_DIR": str(self.stub),
            "PATH": f"{self.stub}{os.pathsep}{os.environ['PATH']}",
        }
        for k in (
            "CLAUDE_CODE_OAUTH_TOKEN",
            "ANTHROPIC_API_KEY",
            "MERGE_ALLOW_GATE_CHANGES",
            "SANDBOX_MEMORY",
            "SANDBOX_CPUS",
            "SANDBOX_TIMEOUT",
        ):
            self.env.pop(k, None)
        self.repo = self.host("proj")

    def host(self, dirname):
        """A copy of the prepared host repo under the given directory name."""
        shutil.copytree(PROTO / "proj", self.tmp / dirname)
        return self.tmp / dirname

    def git(self, cwd, *args, check=True):
        r = subprocess.run([GIT, *args], cwd=cwd, env=self.env, capture_output=True, text=True)
        if check:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    write = staticmethod(write)

    def run_sh(self, script, *args, cwd=None, stdin=None, **env):
        return sh(f"tools/sandbox/{script}", *args, cwd=cwd or self.repo, env={**self.env, **env}, stdin=stdin)

    def calls(self, stub=None):
        if self._calls is not None and stub is None:
            return self._calls
        f = (stub or self.stub) / "calls"
        raw = f.read_bytes().decode("utf-8", errors="replace") if f.exists() else ""
        out = []
        for rec in raw.split("\x1e"):
            parts = rec.split("\x1f")[:-1] if rec else []
            if parts:
                out.append((parts[0], parts[1:]))
        return out

    def docker_calls(self, sub=None):
        """Argument lists of the docker calls, optionally only those whose first argument is `sub`."""
        return [a for _msys, a in self.calls() if sub is None or a[0] == sub]

    def entry_runs(self, sub):
        return [a for a in self.docker_calls("run") if "sandbox-entry" in a and a[a.index("sandbox-entry") + 1] == sub]

    def entry_run(self, sub):
        res = self.entry_runs(sub)
        self.assertEqual(len(res), 1, res)
        return res[0]

    def stub_file(self, name, text=""):
        (self.stub / name).write_text(text, encoding="utf-8", newline="\n")

    def world(self, tag, repo=True):
        """An independent copy of the stub (and host repo) so a scenario can run next to others in parallel."""
        w = self.tmp / tag
        shutil.copytree(self.stub, w / "stub")
        env = {"STUB_DIR": str(w / "stub"), "PATH": f"{w / 'stub'}{os.pathsep}{os.environ['PATH']}"}
        if repo:
            shutil.copytree(self.repo, w / "proj")
        return SimpleNamespace(stub=w / "stub", repo=w / "proj" if repo else self.repo, env=env)

    @staticmethod
    def parallel(*jobs):
        """Results of the jobs (callables), run in threads: the time goes into child processes, not Python."""
        with ThreadPoolExecutor(len(jobs)) as ex:
            return [f.result() for f in [ex.submit(j) for j in jobs]]

    def mutated(self):
        """Docker calls that change something besides the sandbox volume's own clone."""
        return [a for a in self.docker_calls() if a[0] in ("rm", "network", "create", "start", "build")]


class Refusals(Base):
    def assert_refused(self, r, text):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(text, r.stdout + r.stderr)

    def assert_nothing_changed(self):
        subs = {a[0] for a in self.docker_calls()}
        self.assertFalse(subs & {"build", "run", "create", "start", "network", "rm"}, subs)

    def test_no_docker_daemon(self):
        self.stub_file("no-daemon")
        self.assert_refused(self.run_sh("run.sh", "--check"), "Docker")
        self.assert_nothing_changed()

    def test_model_run_needs_a_token(self):
        self.assert_refused(self.run_sh("run.sh"), "CLAUDE_CODE_OAUTH_TOKEN")
        self.assert_nothing_changed()

    def test_not_a_git_repo(self):
        plain = self.tmp / "plain"
        shutil.copytree(S, plain / "tools" / "sandbox")
        self.assert_refused(sh("tools/sandbox/run.sh", "--check", cwd=plain, env=self.env), "git repo")

    def test_no_local_main(self):
        self.git(self.repo, "branch", "-m", "trunk")
        self.assert_refused(self.run_sh("run.sh", "--check"), "main")

    def test_guard_must_be_committed_on_main(self):
        self.git(self.repo, "rm", "-q", "--cached", "tools/guard/guard.py")
        self.git(self.repo, "commit", "-qm", "guard out of main")
        self.assertTrue((self.repo / "tools/guard/guard.py").exists())  # still on disk, untracked: does not count
        self.assert_refused(self.run_sh("run.sh", "--check"), "tools/guard/guard.py")

    def test_bad_options(self):
        for args in (["--bogus"], ["--check", "--shell"], ["--force"], ["--name"], ["--remove", "--check"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_sh("run.sh", *args).returncode, 2)

    def test_second_run_with_same_name_is_refused_before_any_change(self):
        self.stub_file("ps.out", "abc123\n")
        self.assert_refused(self.run_sh("run.sh", "--check"), "already running")
        self.assertEqual({a[0] for a in self.docker_calls()}, {"info", "ps"})
        (self.stub / "calls").unlink()
        self.assert_refused(self.run_sh("run.sh", "--remove"), "already running")

    def test_a_start_that_loses_the_race_during_the_build_changes_nothing(self):
        self.stub_file("ps.out.2", "abc123\n")  # 1st check: free, 2nd (after the build, before the clone): taken
        self.assert_refused(self.run_sh("run.sh", "--check"), "already running")
        self.assertEqual(self.entry_runs("sync"), [])
        self.assertEqual([a[0] for a in self.mutated()], ["build", "build"])  # the build is the only change

    def test_a_start_that_loses_the_race_after_the_clone_removes_nothing_of_the_winner(self):
        self.stub_file("ps.out.3", "abc123\n")  # 3rd check: right before the stale-object cleanup
        self.assert_refused(self.run_sh("run.sh", "--check"), "already running")
        self.assertEqual([a[0] for a in self.mutated()], ["build", "build"])  # no rm, no network, no create
        self.assertEqual(self.docker_calls("rm"), [])

    def test_diverged_sandbox_is_refused_before_network_or_model(self):
        self.stub_file("rc.sync", "2\n")
        r = self.run_sh("run.sh", CLAUDE_CODE_OAUTH_TOKEN=TOKEN)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.docker_calls("network"), [])
        self.assertEqual(self.entry_runs("run"), [])
        self.assertEqual(self.docker_calls("rm"), [])

    def test_build_failure_is_fatal_even_with_an_old_image(self):
        self.stub_file("build-fails")  # an image from an earlier run exists (no `no-image` file): still no reuse
        r = self.run_sh("run.sh", "--check")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("build boom", r.stdout + r.stderr)
        self.assertNotIn("existing", r.stdout + r.stderr)
        self.assertEqual(self.entry_runs("sync"), [])
        self.assertEqual(self.docker_calls("network"), [])
        self.assertEqual(self.docker_calls("image"), [])


class RunIsolation(Base):
    _shared = None

    def shared(self):
        """One default model run (dirty main, both credentials, limits, a denied host) that most tests only read."""
        cls = type(self)
        if cls._shared is None:
            self.write(self.repo, "src/app.py", "x = 2  # uncommitted\n")
            self.write(self.repo, "untracked.txt", "untracked\n")
            self.stub_file(
                "access.log",
                "TCP_DENIED/403 CONNECT example.com:443\nTCP_DENIED/403 CONNECT example.com:443\n"
                "TCP_DENIED/403 GET http://evil.test/x\nTCP_TUNNEL/200 CONNECT api.anthropic.com:443\n",
            )
            env = {
                "CLAUDE_CODE_OAUTH_TOKEN": TOKEN,
                "ANTHROPIC_API_KEY": "key-SECRET",
                "SANDBOX_MEMORY": "3g",
                "SANDBOX_CPUS": "1.5",
            }
            r = self.run_sh("run.sh", **env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            data = (self.stub / "sync.stdin").read_bytes()
            cls._shared = (r, self.calls(), data, str(self.tmp), self.git(self.repo, "rev-parse", "main"))
        self.r, self._calls, self.sync_stdin, self.tmp_str, self.head = cls._shared
        return self.r

    def go(self, *args, **env):
        r = self.run_sh("run.sh", *args, **env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def test_code_goes_in_as_a_bundle_of_main_on_stdin_only(self):
        r = self.shared()
        sync = self.entry_run("sync")
        self.assertIn("-i", sync)
        self.assertEqual(values(sync, "--network"), ["none"])
        self.assertTrue(self.sync_stdin.startswith(b"# v"), self.sync_stdin[:20])
        self.assertIn(b"refs/heads/main", self.sync_stdin)
        self.assertIn(self.head.encode(), self.sync_stdin[:200])
        self.assertIn("uncommitted", r.stdout + r.stderr)  # dirty main and untracked file: warned, not included

    def test_no_host_path_mounts_no_socket_no_remote(self):
        self.shared()
        for a in self.docker_calls():
            joined = " ".join(a)
            self.assertNotIn("docker.sock", joined)
            self.assertFalse({"--privileged", "--cap-add", "--volumes-from", "--mount", "--device"} & set(a), a)
            self.assertNotIn("host", values(a, "--network"))
            self.assertNotIn("host", values(a, "--pid"))
            for v in values(a, "-v"):
                self.assertRegex(v, r"^factory-sandbox-proj:/work(:ro)?$")
            if a[0] != "build":
                self.assertNotIn(self.tmp_str, joined)
        self.assertNotIn("origin", " ".join(" ".join(a) for a in self.docker_calls()))

    def test_every_container_is_dropped_and_limited(self):
        self.shared()
        runs = [a for a in self.docker_calls() if a[0] in ("run", "create")]
        self.assertGreaterEqual(len(runs), 3, runs)  # sync, proxy, model
        for a in runs:
            with self.subTest(args=a[:6]):
                self.assertEqual(values(a, "--cap-drop"), ["ALL"])
                self.assertIn("no-new-privileges", values(a, "--security-opt"))
                self.assertTrue(values(a, "--pids-limit"), a)
                self.assertFalse({"-u", "--user"} & set(a), a)
        model = self.entry_run("run")
        self.assertEqual(values(model, "--memory"), ["3g"])
        self.assertEqual(values(model, "--cpus"), ["1.5"])

    def test_agent_only_on_internal_network_via_proxy(self):
        self.shared()
        net = self.docker_calls("network")
        create = [a for a in net if a[1] == "create"]
        self.assertEqual(len(create), 1)
        self.assertIn("--internal", create[0])
        name = create[0][-1]
        self.assertTrue(name.startswith("factory-sandbox-proj"), name)
        model = self.entry_run("run")
        self.assertEqual(values(model, "--network"), [name])
        env = {e.split("=", 1)[0]: e.split("=", 1)[1] for e in values(model, "-e") if "=" in e}
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            self.assertRegex(env[k], r"^http://[\w.-]+:3128$")
        proxy = self.docker_calls("create")
        self.assertEqual(len(proxy), 1)
        self.assertEqual(values(proxy[0], "--network"), [name])
        connect = [a for a in net if a[1] == "connect"]
        self.assertTrue(any("bridge" in a for a in connect), connect)  # the proxy's way out
        self.assertFalse(any(name in a and "bridge" in a for a in connect))

    def test_token_by_name_and_only_for_the_model_run(self):
        self.shared()
        text = " ".join(" ".join(a) for a in self.docker_calls())
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("key-SECRET", text)
        model = self.entry_run("run")
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", model)
        self.assertIn("ANTHROPIC_API_KEY", model)
        for a in self.docker_calls():
            if a != model:
                self.assertFalse({"CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"} & set(a), a)

    def test_time_limit_is_handed_to_the_model_run_only(self):
        self.shared()
        self.assertNotIn("SANDBOX_TIMEOUT", " ".join(" ".join(a) for a in self.docker_calls()))  # entry.sh default
        w = self.world("limit")
        self.run_sh("run.sh", cwd=w.repo, ANTHROPIC_API_KEY="k", SANDBOX_TIMEOUT="90m", **w.env)
        runs = [a for _m, a in self.calls(w.stub) if a[0] == "run"]
        self.assertEqual([a[-2] for a in runs if "SANDBOX_TIMEOUT=90m" in values(a, "-e")], ["run"])

    def test_git_identity_from_host_config(self):
        self.shared()
        env = set(values(self.entry_run("run"), "-e"))
        for who in ("AUTHOR", "COMMITTER"):
            self.assertIn(f"GIT_{who}_NAME=Host User", env)
            self.assertIn(f"GIT_{who}_EMAIL=host@example.com", env)

    def test_msys_path_conversion_is_off_for_every_docker_call(self):
        self.shared()
        self.assertTrue(all(m == "MSYS=1" for m, _ in self.calls()), self.calls())

    def test_build_has_both_targets_and_the_sandbox_dir_as_context(self):
        self.shared()
        builds = self.docker_calls("build")
        self.assertEqual(sorted(values(b, "--target")[0] for b in builds), ["agent", "proxy"])
        for b in builds:
            self.assertEqual(Path(b[-1].replace("\\", "/")).name, "sandbox")

    def test_default_prompt_and_denied_hosts_and_fetch_command_are_printed(self):
        out = self.shared().stdout
        self.assertEqual(self.entry_run("run")[-1], "Run the lowest open milestone")
        self.assertEqual(out.count("example.com"), 1, out)
        self.assertIn("evil.test", out)
        self.assertNotIn("api.anthropic.com", out)
        self.assertIn("tools/sandbox/fetch.sh", out)

    def assert_names_start_with(self, prefix):
        names = []
        for a in self.docker_calls():
            names += values(a, "--name") + values(a, "-t") + values(a, "--network")
            names += [v.split(":")[0] for v in values(a, "-v")]
            if a[0] in ("network", "rm"):
                names += [x for x in a[1:] if not x.startswith("-")]
        names = [n for n in names if n not in ("none", "create", "connect", "rm", "bridge", "proxy")]
        self.assertTrue(names)
        for n in names:
            self.assertTrue(n.startswith(prefix), n)

    def test_check_needs_no_token_and_the_default_name_is_the_sanitised_directory(self):
        r = self.run_sh("run.sh", "--check", cwd=self.host("My App_1"))  # no credentials in the env
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.entry_run("check")
        self.assert_names_start_with("factory-sandbox-my-app_1")

    def test_shell_never_gets_a_token_reads_stdin_and_takes_the_name_option(self):
        r = self.run_sh(
            "run.sh",
            "--shell",
            "--name",
            "Other",
            stdin="id -u\n",
            ANTHROPIC_API_KEY="key-SECRET",
            CLAUDE_CODE_OAUTH_TOKEN=TOKEN,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = (self.stub / "calls").read_text(encoding="utf-8", errors="replace")
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", text)
        self.assertNotIn("ANTHROPIC_API_KEY", text)
        a = self.entry_run("shell")
        self.assertIn("-i", a)  # no TTY here: the script comes from stdin, no -t
        self.assertNotIn("-t", a)
        self.assert_names_start_with("factory-sandbox-other")

    def test_exit_code_is_claudes_prompt_is_one_argument_and_cleanup_happens(self):
        self.stub_file("rc.run", "3\n")
        r = self.run_sh("run.sh", "Run", "task", "BACK-3", ANTHROPIC_API_KEY="key-SECRET")  # the key alone is enough
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        model = self.entry_run("run")
        self.assertEqual(model[-1], "Run task BACK-3")
        self.assertIn("ANTHROPIC_API_KEY", model)
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", model)
        self.assert_cleaned()

    def assert_cleaned(self):
        rm = self.docker_calls("rm")
        self.assertTrue(any("-f" in a and any(x.endswith("-proxy") for x in a) for a in rm), rm)
        self.assertTrue(any(a[1:2] == ["rm"] for a in self.docker_calls("network")))
        self.assertIn(self.calls()[-1][1][0], ("rm", "network"))

    @unittest.skipUnless(BASH and subprocess.run([BASH, "-c", "test -r /proc/self/stat"]).returncode == 0, "no /proc")
    def test_proxy_and_network_removed_on_interrupt(self):
        self.stub_file("interrupt")
        r = self.run_sh("run.sh", CLAUDE_CODE_OAUTH_TOKEN=TOKEN)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assert_cleaned()


class Remove(Base):
    def remove(self, status, *args, w=None):
        w = w or SimpleNamespace(stub=self.stub, repo=self.repo, env={})
        (w.stub / "status.out").write_text(status, encoding="utf-8", newline="\n")
        return self.run_sh("run.sh", "--remove", *args, cwd=w.repo, **w.env)

    def removed(self, w=None):
        return any(a[1:2] == ["rm"] and a[0] == "volume" for _m, a in self.calls((w or self).stub))

    def sha(self, rev="main"):
        return self.git(self.repo, "rev-parse", rev)

    def test_clean_sandbox_is_removed_after_a_read_only_look_without_network(self):
        for status in ("", f"main {self.sha()}\n"):
            with self.subTest(status=status):
                (self.stub / "calls").unlink(missing_ok=True)
                r = self.remove(status)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertTrue(self.removed())
                a = self.entry_run("status")
                self.assertEqual(values(a, "--network"), ["none"])
                self.assertEqual(values(a, "-v"), ["factory-sandbox-proj:/work:ro"])

    def test_sandbox_behind_host_is_removed(self):
        old = self.sha()
        self.write(self.repo, "src/new.py", "y = 1\n")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "more")
        self.assertEqual(self.remove(f"main {old}\n").returncode, 0)
        self.assertTrue(self.removed())

    def test_unmerged_work_is_refused_unless_forced(self):
        cases = {
            "unknown commit": f"main {'ab' * 20}\n",
            "extra branch": f"main {self.sha()}\nbranch feature\n",
            "extra worktree": f"main {self.sha()}\nworktree /work/repo/.claude/worktrees/x\n",
        }
        worlds = {label: self.world(label.replace(" ", "-"), repo=False) for label in cases}
        jobs = [lambda label=label, st=st: self.remove(st, w=worlds[label]) for label, st in cases.items()]
        forced = self.world("forced", repo=False)
        results = self.parallel(*jobs, lambda: self.remove(cases["extra worktree"], "--force", w=forced))
        for (label, _), r in zip(cases.items(), results, strict=False):
            with self.subTest(label):
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertFalse(self.removed(worlds[label]))
                self.assertIn("--force", r.stdout + r.stderr)
        self.assertEqual(results[-1].returncode, 0, results[-1].stdout + results[-1].stderr)
        self.assertTrue(self.removed(forced))

    def test_commit_fetched_but_not_applied_is_still_unmerged(self):
        self.git(self.repo, "checkout", "-q", "-b", "other")
        self.write(self.repo, "src/o.py", "o = 1\n")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "o")
        other = self.sha("other")
        self.git(self.repo, "checkout", "-q", "main")
        self.assertEqual(self.remove(f"main {other}\n").returncode, 2)

    def test_missing_volume_is_nothing_to_do(self):
        self.stub_file("no-volume")
        r = self.run_sh("run.sh", "--remove")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(self.removed())


@unittest.skipUnless(BASH and GIT, "bash or git missing")
class Entry(Base):
    """entry.sh sync/status/bundle with a real git, the volume replaced by a temp dir (SANDBOX_WORK)."""

    def setUp(self):
        super().setUp()
        self.work = self.tmp / "work"
        self.sb = self.work / "repo"

    def entry(self, *args, stdin=None):
        env = {**self.env, "SANDBOX_WORK": self.work.as_posix()}
        r = subprocess.run([BASH, (S / "entry.sh").as_posix(), *args], env=env, input=stdin, capture_output=True)
        return r.returncode, r.stdout.decode(errors="replace"), r.stderr.decode(errors="replace")

    def bundle(self):
        return subprocess.run(
            [GIT, "-C", str(self.repo), "bundle", "create", "-", "main"], capture_output=True, env=self.env
        ).stdout

    def sync(self):
        return self.entry("sync", stdin=self.bundle())

    def commit(self, repo, rel, text="n = 1\n"):
        self.write(repo, rel, text)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", f"add {rel}")

    def test_first_sync_clones_without_a_remote(self):
        rc, out, err = self.sync()
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.git(self.sb, "rev-parse", "main"), self.git(self.repo, "rev-parse", "main"))
        self.assertEqual(self.git(self.sb, "branch", "--show-current"), "main")
        self.assertEqual(self.git(self.sb, "remote"), "")
        self.assertTrue((self.sb / "tools/guard/guard.py").exists())

    def test_resume_fast_forwards_when_host_moved(self):
        self.sync()
        self.commit(self.repo, "src/b.py")
        rc, out, err = self.sync()
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.git(self.sb, "rev-parse", "main"), self.git(self.repo, "rev-parse", "main"))
        self.assertTrue((self.sb / "src/b.py").exists())
        self.assertEqual(self.git(self.sb, "branch", "--list"), "* main")

    def test_resume_keeps_sandbox_work_when_ahead(self):
        self.sync()
        self.commit(self.sb, "src/agent.py")
        mine = self.git(self.sb, "rev-parse", "main")
        rc, out, err = self.sync()
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.git(self.sb, "rev-parse", "main"), mine)

    def test_diverged_is_refused_with_the_way_out(self):
        self.sync()
        self.commit(self.sb, "src/agent.py")
        mine = self.git(self.sb, "rev-parse", "main")
        self.commit(self.repo, "src/host.py")
        rc, out, err = self.sync()
        self.assertEqual(rc, 2, out + err)
        self.assertIn("diverged", out + err)
        self.assertIn("--remove --force", out + err)
        self.assertEqual(self.git(self.sb, "rev-parse", "main"), mine)

    def test_status_lists_main_extra_branches_and_worktrees_and_bundle_carries_main(self):
        self.assertEqual(self.entry("status"), (0, "", ""))  # no clone yet
        self.sync()
        self.assertEqual(self.entry("status")[1].split(), ["main", self.git(self.sb, "rev-parse", "main")])
        self.git(self.sb, "worktree", "add", "-q", "-b", "feature", str(self.work / "wt"))
        lines = self.entry("status")[1].splitlines()
        self.assertIn("branch feature", lines)
        self.assertEqual(len([x for x in lines if x.startswith("worktree ")]), 1)
        self.commit(self.sb, "src/agent.py")
        b = self.tmp / "out.bundle"
        b.write_bytes(
            subprocess.run(
                [BASH, (S / "entry.sh").as_posix(), "bundle"],
                env={**self.env, "SANDBOX_WORK": self.work.as_posix()},
                capture_output=True,
            ).stdout
        )
        self.assertIn(self.git(self.sb, "rev-parse", "main"), self.git(self.tmp, "bundle", "list-heads", str(b)))

    def test_unknown_command_fails(self):
        self.assertEqual(self.entry("nonsense")[0], 2)


@unittest.skipUnless(BASH and GIT, "bash or git missing")
class ModelRun(Base):
    """entry.sh run with a stub `claude` (and a pass-through `jq`)."""

    CEILING = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"

    def go(self, claude, **env):
        self.stub_file("claude", f"#!/usr/bin/env bash\n{claude}\n")
        self.stub_file("jq", '#!/usr/bin/env bash\nf="${!#}"; if [ -f "$f" ]; then cat "$f"; else cat; fi\n')
        work = self.tmp / "work"
        if not work.exists():
            shutil.copytree(PROTO / "sb", work / "repo")
        full = {**self.env, "SANDBOX_WORK": work.as_posix(), "HOME": (work / "home").as_posix(), **env}
        full.pop(self.CEILING, None)
        return sh((S / "entry.sh").as_posix(), "run", "Go", cwd=self.tmp, env=full)

    def test_waits_for_background_agents_and_keeps_claudes_code(self):
        r = self.go(f'echo "ceiling=${self.CEILING}"; echo "Notice: x" >&2; exit 3')
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("ceiling=0\n", r.stdout)
        self.assertIn("Notice: x", r.stderr)

    def test_dropped_background_work_fails_the_run(self):
        line = "Background tasks still running after 600s; terminating: orchestrator"
        r = self.go(f'echo "{line}" >&2')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(line, r.stderr)
        self.assertEqual(self.go('echo "a report on: Background tasks still running" >&2').returncode, 0)

    def test_time_limit(self):
        r = self.go("exec sleep 30", SANDBOX_TIMEOUT="1s")
        self.assertEqual(r.returncode, 124, r.stdout + r.stderr)
        self.assertIn("SANDBOX_TIMEOUT", r.stderr)


@unittest.skipUnless(BASH and GIT, "bash or git missing")
class Fetch(Base):
    _shared = None
    _other = None

    def setUp(self):
        super().setUp()
        shutil.copytree(PROTO / "sb", self.tmp / "sb")
        self.sb = self.tmp / "sb"
        self.ref = "refs/sandbox/proj/main"

    def sandbox_commit(self, *files, msg=None):
        for rel, text in files:
            self.write(self.sb, rel, text)
        self.git(self.sb, "add", "-A", "-f")
        self.git(self.sb, "commit", "-qm", msg or f"sandbox: {files[0][0]}")
        self.git(self.sb, "bundle", "create", str(self.stub / "bundle"), "main")

    def fetch(self, *args, **env):
        return self.run_sh("fetch.sh", *args, **env)

    def main(self):
        return self.git(self.repo, "rev-parse", "main")

    def shared(self):
        """One fetch of a sandbox with feature work and every kind of gate change; several tests read its output."""
        cls = type(self)
        if cls._shared is None:
            narrowed = (
                (self.sb / "tools/merge-worktree.sh").read_text(encoding="utf-8").replace("tools/verify.sh ", "", 1)
            )
            self.sandbox_commit(
                ("src/feature.py", "n = 1\n"),
                ("tools/merge-worktree.sh", narrowed),  # the fetched side narrows its own gate list
                ("tools/verify.sh", "exit 0 # weaker\n"),
                ("tools/sandbox/run.sh", "# edited\n"),
                ("tools/quality/baseline/crap.txt", "fn_a 12\n"),  # only removed lines: paid-down debt
                ("tools/quality/baseline/dry.txt", "d1\nd2\n"),  # a line added
                msg="sandbox: feature and gate edits",
            )
            before, other = self.main(), self.world("other")  # the same sandbox fetched under another --name, alongside
            r, r2 = self.parallel(lambda: self.fetch(), lambda: self.fetch_in(other, "--name", "Other"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            cls._other = (
                r2,
                self.calls(other.stub),
                self.git(other.repo, "rev-parse", "--verify", "refs/sandbox/other/main"),
            )
            after = (
                before,
                self.main(),
                self.git(self.repo, "rev-parse", self.ref),
                self.git(self.sb, "rev-parse", "main"),
            )
            cls._shared = (r, self.calls(), after, (self.repo / "src/feature.py").exists())
        self.r, self._calls, self.after, self.feature_on_host = cls._shared
        return self.r

    def test_fetch_shows_commits_diffstat_gate_files_and_changes_nothing(self):
        r = self.shared()
        self.assertIn("sandbox: feature and gate edits", r.stdout)
        self.assertRegex(r.stdout, r"src/feature.py\s+\|")
        self.assertIn("--apply", r.stdout)
        before, main_after, ref, sandbox_main = self.after
        self.assertEqual(main_after, before)
        self.assertEqual(ref, sandbox_main)
        self.assertFalse(self.feature_on_host)

    def test_fetch_reads_the_volume_read_only_without_network(self):
        self.shared()
        a = self.entry_run("bundle")
        self.assertEqual(values(a, "--network"), ["none"])
        self.assertEqual(values(a, "-v"), ["factory-sandbox-proj:/work:ro"])
        self.assertEqual(values(a, "--cap-drop"), ["ALL"])
        self.assertIn("no-new-privileges", values(a, "--security-opt"))
        self.assertTrue(all(m == "MSYS=1" for m, _ in self.calls()))

    def test_gate_list_comes_from_host_main_and_baselines_may_only_shrink(self):
        gate = self.shared().stdout.split("gate files")[1]
        self.assertIn("tools/verify.sh", gate)  # listed although the fetched side dropped it from its own list
        self.assertIn("tools/merge-worktree.sh", gate)
        self.assertIn("tools/sandbox/run.sh", gate)  # tools/sandbox is a gate path
        self.assertIn("baseline/dry.txt", gate)
        self.assertNotIn("baseline/crap.txt", gate)
        self.assertNotIn("src/feature.py", gate)

    def test_unreadable_gate_list_on_host_main_refuses(self):
        self.write(self.repo, "tools/merge-worktree.sh", "#!/usr/bin/env bash\nbaselines=tools/quality/baseline/\n")
        self.git(self.repo, "commit", "-qam", "drop gate_paths")
        self.sandbox_commit(("src/feature.py", "n = 1\n"))
        r = self.fetch()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("gate_paths", r.stdout + r.stderr)

    def test_apply_fast_forwards_main_never_runs_fetched_code_or_pushes(self):
        bare = self.tmp / "origin.git"
        self.git(self.tmp, "init", "-q", "--bare", str(bare))
        self.git(self.repo, "remote", "add", "origin", str(bare))
        self.git(self.repo, "push", "-q", "origin", "main")
        mark = self.tmp / "hook-ran"
        self.write(self.repo, ".git/hooks/post-merge", f"#!/bin/sh\ntouch '{mark.as_posix()}'\n")
        self.sandbox_commit(("src/feature.py", "n = 1\n"), ("tools/runme.sh", f"touch '{mark.as_posix()}'\n"))
        pushed = self.git(bare, "rev-parse", "main")
        r = self.fetch("--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.main(), self.git(self.sb, "rev-parse", "main"))
        self.assertTrue((self.repo / "src/feature.py").exists())
        self.assertFalse(mark.exists())
        self.assertEqual(self.git(bare, "rev-parse", "main"), pushed)

    def fetch_in(self, w, *args, **env):
        return self.run_sh("fetch.sh", *args, cwd=w.repo, **{**w.env, **env})

    def test_apply_refuses_gate_changes_unless_a_person_allows_and_never_runs_the_fetched_script(self):
        mark = self.tmp / "ran"
        self.sandbox_commit(
            ("tools/verify.sh", "exit 0 # weaker\n"), ("tools/merge-worktree.sh", f"touch '{mark.as_posix()}'\n")
        )
        before, allowed = self.main(), self.world("allowed")
        refused, ok = self.parallel(
            lambda: self.fetch("--apply"), lambda: self.fetch_in(allowed, "--apply", MERGE_ALLOW_GATE_CHANGES="1")
        )
        self.assertEqual(refused.returncode, GATE_CHANGED, refused.stdout + refused.stderr)
        self.assertIn("tools/verify.sh", refused.stdout)
        self.assertEqual(self.main(), before)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertEqual(self.git(allowed.repo, "rev-parse", "main"), self.git(self.sb, "rev-parse", "main"))
        self.assertFalse(mark.exists())

    def test_apply_refusals_leave_main_untouched(self):
        self.sandbox_commit(("src/feature.py", "n = 1\n"))
        side, dirty, ahead = self.world("side"), self.world("dirty"), self.world("ahead")
        self.git(side.repo, "checkout", "-q", "-b", "side")  # not on main
        self.write(dirty.repo, "src/app.py", "x = 99\n")  # dirty main
        self.write(ahead.repo, "src/host.py", "h = 1\n")  # main moved on: not a fast-forward
        self.git(ahead.repo, "add", "-A")
        self.git(ahead.repo, "commit", "-qm", "host moved")
        before = {w.repo: self.git(w.repo, "rev-parse", "main") for w in (side, dirty, ahead)}
        results = self.parallel(*[lambda w=w: self.fetch_in(w, "--apply") for w in (side, dirty, ahead)])
        for w, code, r in zip((side, dirty, ahead), (2, 3, 2), results, strict=True):
            with self.subTest(w.repo.name):
                self.assertEqual(r.returncode, code, r.stdout + r.stderr)
                self.assertEqual(self.git(w.repo, "rev-parse", "main"), before[w.repo])
                self.assertFalse((w.repo / "src/feature.py").exists())
        self.assertIn("fast-forward", results[2].stdout + results[2].stderr)

    def test_apply_never_overwrites_host_files_that_git_does_not_track(self):
        """A fast-forward silently replaces an IGNORED host file (.env) with the sandbox's committed one."""
        mine = {
            ".env": "HOST SECRET\n",
            "local.cfg": "HOST LOCAL\n",
            "notes.txt": "HOST NOTES\n",
        }  # ignored x2, untracked
        self.sandbox_commit(*((rel, "FROM SANDBOX\n") for rel in mine), ("src/feature.py", "n = 1\n"))
        clear, clash = self.world("clear"), self.world("clash")  # the host has none of the files / all of them
        (clash.repo / ".git/info").mkdir(exist_ok=True)
        self.write(clash.repo, ".git/info/exclude", "local.cfg\n")
        for rel, text in mine.items():
            self.write(clash.repo, rel, text)
        before = self.git(clash.repo, "rev-parse", "main")
        refused, applied = self.parallel(
            lambda: self.fetch_in(clash, "--apply"), lambda: self.fetch_in(clear, "--apply")
        )
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        for rel, text in mine.items():
            self.assertIn(rel, refused.stdout + refused.stderr)
            self.assertEqual((clash.repo / rel).read_text(encoding="utf-8"), text)
        self.assertEqual(self.git(clash.repo, "rev-parse", "main"), before)
        self.assertFalse((clash.repo / "src/feature.py").exists())
        self.assertEqual(self.git(clash.repo, "rev-parse", self.ref), self.git(self.sb, "rev-parse", "main"))  # kept
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)  # the same commit applies without them
        self.assertEqual((clear.repo / ".env").read_text(encoding="utf-8").strip(), "FROM SANDBOX")

    def test_nothing_new_is_a_message_not_an_error(self):
        self.git(self.sb, "bundle", "create", str(self.stub / "bundle"), "main")
        r = self.fetch("--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nothing new", r.stdout.lower())

    def test_preconditions(self):
        self.sandbox_commit(("src/feature.py", "n = 1\n"))
        no_volume, no_daemon, no_main = self.world("no-volume"), self.world("no-daemon"), self.world("no-main")
        (no_volume.stub / "no-volume").write_text("")
        (no_daemon.stub / "no-daemon").write_text("")
        self.git(no_main.repo, "branch", "-m", "trunk")
        for r in self.parallel(*[lambda w=w: self.fetch_in(w) for w in (no_volume, no_daemon, no_main)]):
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_name_option_selects_volume_and_ref(self):
        self.shared()
        r, calls, ref = type(self)._other
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        bundle = [a for _m, a in calls if "sandbox-entry" in a and a[a.index("sandbox-entry") + 1] == "bundle"]
        self.assertEqual(values(bundle[0], "-v"), ["factory-sandbox-other:/work:ro"])
        self.assertEqual(ref, self.after[3])

    def test_damaged_bundle_is_rejected(self):
        self.sandbox_commit(("src/feature.py", "n = 1\n"))
        data = (self.stub / "bundle").read_bytes()
        (self.stub / "bundle").write_bytes(data[: len(data) // 2])
        before = self.main()
        r = self.fetch("--apply")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.main(), before)

    def test_object_that_fails_fsck_is_rejected(self):
        tree = self.git(self.sb, "rev-parse", "HEAD^{tree}")
        parent = self.git(self.sb, "rev-parse", "HEAD")
        ident = "A <a@example.com> 1 +9999999"  # packs and bundles fine, but fsck: badTimezone
        raw = f"tree {tree}\nparent {parent}\nauthor {ident}\ncommitter {ident}\n\nbad\n"
        p = subprocess.run(
            [GIT, "-C", str(self.sb), "hash-object", "-t", "commit", "-w", "--stdin", "--literally"],
            input=raw.encode(),  # bytes: text mode would turn \n into \r\n on Windows
            capture_output=True,
            env=self.env,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        (self.sb / ".git/refs/heads/main").write_text(p.stdout.decode().strip() + "\n")  # update-ref would refuse
        self.git(self.sb, "bundle", "create", str(self.stub / "bundle"), "main")
        before = self.main()
        r = self.fetch("--apply")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("fsck", r.stdout + r.stderr)
        self.assertEqual(self.main(), before)
        self.assertEqual(self.git(self.repo, "for-each-ref", "refs/sandbox"), "")


class Image(unittest.TestCase):
    def read(self, name):
        return (S / name).read_text(encoding="utf-8")

    def test_two_targets_pinned_like_the_eval_image_non_root(self):
        df, ev = self.read("Dockerfile"), (ROOT / "factory-eval" / "Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(df, r"(?m)^FROM node:\S+ AS base$")
        self.assertRegex(df, r"(?m)^FROM base AS agent$")
        self.assertRegex(df, r"(?m)^FROM base AS proxy$")
        for arg in ("CLAUDE_CODE_VERSION", "BACKLOG_VERSION"):
            self.assertEqual(re.search(rf"ARG {arg}=(\S+)", df).group(1), re.search(rf"ARG {arg}=(\S+)", ev).group(1))
        for part in df.split("FROM base AS ")[1:]:
            self.assertNotRegex(part, r"(?m)^USER (root|0)\b")
            self.assertRegex(part, r"(?m)^USER \S+")
        self.assertIn("ENV", df)
        for var in ("DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"):
            self.assertIn(var, df)
        for pkg in ("git", "jq", "python3", "python-is-python3", "ripgrep", "curl", "ca-certificates"):
            self.assertRegex(df, rf"\b{pkg}\b")

    def test_toolchain_slot_is_a_comment_so_it_builds_unfilled(self):
        slot = [x for x in self.read("Dockerfile").splitlines() if "<SLOT:" in x]
        self.assertTrue(slot)
        self.assertTrue(all(x.lstrip().startswith("#") for x in slot), slot)

    def test_crlf_checkouts_cannot_break_the_image(self):
        df = self.read("Dockerfile")
        strip = "sed -i 's/\\r$//'"
        self.assertIn(f"COPY entry.sh /usr/local/bin/sandbox-entry\nRUN {strip} /usr/local/bin/sandbox-entry", df)
        copy = "COPY squid.conf allowed-domains.txt /etc/squid/\n"
        self.assertIn(f"{copy}RUN {strip} /etc/squid/squid.conf /etc/squid/allowed-domains.txt", df)

    def test_squid_allows_only_listed_domains_and_denies_raw_ips_first(self):
        conf = [x.strip() for x in self.read("squid.conf").splitlines() if x.strip() and not x.startswith("#")]
        http = [x for x in conf if x.startswith("http_access")]
        self.assertEqual(http[-1], "http_access deny all")
        raw = next(i for i, x in enumerate(http) if "deny" in x and "rawip" in x)
        allow = next(i for i, x in enumerate(http) if x.startswith("http_access allow") and "allowed" in x)
        self.assertLess(raw, allow)
        self.assertIn('acl allowed dstdomain "/etc/squid/allowed-domains.txt"', conf)
        self.assertTrue(any(x.startswith("acl rawip dstdom_regex") for x in conf))
        self.assertTrue(any("port 443" in x for x in conf) and any("port 80" in x or "80 443" in x for x in conf))
        self.assertFalse([x for x in http if re.match(r"http_access allow .*\ball$", x)])

    def test_allowed_domains_has_what_the_run_needs_and_no_wildcard_everything(self):
        lines = [
            x.strip() for x in self.read("allowed-domains.txt").splitlines() if x.strip() and not x.startswith("#")
        ]
        for host in ("api.anthropic.com", "registry.npmjs.org"):
            self.assertIn(host, lines)
        self.assertNotIn(".", lines)
        self.assertTrue(all(re.fullmatch(r"\.?[a-z0-9.-]+\.[a-z]+", x) for x in lines), lines)

    def test_scripts_are_bash_and_parse(self):
        for f in ("run.sh", "fetch.sh", "entry.sh"):
            with self.subTest(f=f):
                self.assertTrue(self.read(f).startswith("#!/usr/bin/env bash\n"))
                if BASH:
                    r = subprocess.run([BASH, "-n", (S / f).as_posix()], capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
