"""Secret-scan tests: every rule has a bad and a good case; the repo is clean.

Run: python -m unittest discover -s tests
Bad cases are built from fragments so this file does not trip the scanner.
"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import git_env  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import scan_secrets as ss  # noqa: E402

A = "a" * 40
CASES = {
    "private-key": ("-----BEGIN " + "OPENSSH PRIVATE" + " KEY-----", "-----BEGIN PUBLIC KEY-----"),
    "anthropic-key": ("sk-" + "ant-api03-" + A, "sk-ant-<key>"),
    "openai-key": ("sk-" + "proj-" + A, "task-runner"),
    "github-token": ("gh" + "p_" + "A1" * 18, "ghp_<token>"),
    "aws-access-key": ("AK" + "IA" + "ABCDEFGHIJKLMNOP", "AKIA<key>"),
    "google-api-key": ("AI" + "za" + "B" * 35, "AIza<key>"),
    "slack-token": ("xo" + "xb-" + "1234567890-abc", "xoxb-<token>"),
    "jwt": ("ey" + "J" + A + ".ey" + "J" + A + "." + A, "eyJ<jwt>"),
    "url-credentials": ("https://" + "bob:hunter2" + "@host.local/x", "https://host.local/x"),
    "secret-assignment": ("HEADROOM_PROXY_" + "TOKEN=" + "Zx9" * 6, '"apiKey": "ollama"'),
    "long-hex": ("dcdc" + "0123456789abcdef" * 3, "sha 0123abcd"),
    "email": ("john.doe" + "@" + "gmail.com", "user@example.com"),
    "windows-user-path": ("C:\\" + "Users\\" + "jdoe\\.claude", "C:\\Users\\<user>\\.claude"),
    "unix-home-path": ("/ho" + "me/" + "jdoe/.config", "~/.config/opencode"),
}


class RuleCases(unittest.TestCase):
    def setUp(self):
        self.rules = dict(ss.load_rules())

    def test_every_rule_has_cases(self):
        ids = {r for r in self.rules if r != "denylist"}
        self.assertEqual(ids, set(CASES), "add a bad/good case for each rule")

    def test_bad_cases_match(self):
        for rule_id, (bad, _) in CASES.items():
            with self.subTest(rule=rule_id):
                self.assertTrue(self.rules[rule_id].search(bad), bad)

    def test_good_cases_do_not_match(self):
        for rule_id, (_, good) in CASES.items():
            with self.subTest(rule=rule_id):
                self.assertIsNone(self.rules[rule_id].search(good), good)

    def test_allow_marker_skips_line(self):
        bad = CASES["email"][0]
        rules = ss.load_rules()
        self.assertTrue(ss.scan_text(bad, rules))
        self.assertFalse(ss.scan_text(bad + "  # " + ss.ALLOW_MARKER, rules))

    def test_findings_are_masked(self):
        bad = CASES["anthropic-key"][0]
        _, _, masked = ss.scan_text(bad, ss.load_rules())[0]
        self.assertNotIn(bad, masked)

    def test_sensitive_filenames_blocked_even_for_binary_files(self):
        for name in (
            ".env",
            "app/.env.production",
            ".credentials.json",
            "keys/id_rsa",
            "keys/id_ed25519",
            "keys/client.p12",
            "keys/client.pfx",
        ):
            with self.subTest(name=name), patch.object(ss, "read_text", return_value=None):
                report = ss.scan_files([name], ss.load_rules())
                self.assertTrue(report)
                self.assertIn("[sensitive-file]", report[0])

    def test_license_may_name_holder_but_not_leak_secrets(self):
        rules = [("denylist", re.compile("alice", re.IGNORECASE))] + ss.load_rules()
        text = "Copyright (c) 2026 Alice\nmail alice" + "@corp.io\n"
        with patch.object(ss, "read_text", return_value=text):
            lic = ss.scan_files(["LICENSE"], rules)
            other = ss.scan_files(["README.md"], rules)
        self.assertEqual([r.split("[")[1].split("]")[0] for r in lic], ["email"])
        self.assertIn("denylist", " ".join(other))

    def test_template_filenames_allowed(self):
        for name in (".env.example", ".env.template", "app/.env.sample", "config.json"):
            with self.subTest(name=name), patch.object(ss, "read_text", return_value=""):
                self.assertEqual(ss.scan_files([name], ss.load_rules()), [])


class RepoClean(unittest.TestCase):
    def test_repo_has_no_findings(self):
        report = ss.scan_files(ss.repo_files(ss.ROOT), ss.load_rules(), ss.ROOT)
        self.assertEqual(report, [], "\n" + "\n".join(report))

    def test_logs_stay_gitignored(self):
        # logs/ holds local audits, reviews and TODOs; it must never be tracked.
        tracked = [f for f in ss.repo_files(ss.ROOT) if f.startswith("logs/")]
        self.assertEqual(tracked, [])
        res = subprocess.run(["git", "check-ignore", "-q", "logs/x.md"], cwd=ss.ROOT)
        self.assertEqual(res.returncode, 0, "logs/ not gitignored")

    def test_repo_has_no_public_leftovers(self):
        # Repo-only literals (product names, local paths, LAN IPs): gitignored .public-denylist or
        # env PUBLIC_DENYLIST. Kept apart from .secret-denylist, which other repos' hooks share.
        literals = [x.lower() for x in ss.load_denylist(ss.ROOT / ".public-denylist", "PUBLIC_DENYLIST")]
        if not literals:
            self.skipTest("no .public-denylist")
        hits = []
        for f in ss.repo_files(ss.ROOT):
            text = (ss.read_text(ss.ROOT / f) or "").lower()
            hits += [f"{f}: {lit[:3]}..." for lit in literals if lit in text]
        self.assertEqual(hits, [], "\n" + "\n".join(hits))


SCRIPT = Path(ss.__file__).resolve()
KEY = "-----BEGIN " + "RSA PRIVATE" + " KEY-----"


class OtherRepo(unittest.TestCase):
    """Scanner run from another git repo scans that repo, with this repo's rules."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.repo = Path(cls._tmp.name).resolve()
        subprocess.run(["git", "init", "-q", str(cls.repo)], check=True)
        (cls.repo / "sub").mkdir()
        (cls.repo / "sub" / "bad.txt").write_text(KEY + "\n", encoding="utf-8")
        (cls.repo / "clean.txt").write_text("nothing here\n", encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def run_scan(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], cwd=cwd or self.repo, capture_output=True, text=True
        )

    def test_relative_arg_detected_with_relative_path(self):
        res = self.run_scan("sub/bad.txt")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("sub/bad.txt:1: [private-key]", res.stdout)

    def test_absolute_arg_reported_relative_to_target(self):
        res = self.run_scan(str(self.repo / "sub" / "bad.txt"))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("sub/bad.txt:1: [private-key]", res.stdout)

    def test_clean_file_passes(self):
        for arg in ("clean.txt", str(self.repo / "clean.txt")):
            with self.subTest(arg=arg):
                res = self.run_scan(arg)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertIn("PASS", res.stdout)

    def test_no_args_scans_target_repo_files(self):
        subprocess.run(["git", "add", "-A"], cwd=self.repo, check=True)
        res = self.run_scan()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("sub/bad.txt:1: [private-key]", res.stdout)
        self.assertNotIn("clean.txt", res.stdout)

    def test_relative_arg_resolves_against_cwd_in_subdir(self):
        res = self.run_scan("bad.txt", cwd=self.repo / "sub")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("sub/bad.txt:1: [private-key]", res.stdout)

    def test_non_repo_dir_falls_back_to_cwd(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "k.txt").write_text(KEY + "\n", encoding="utf-8")
            res = self.run_scan("k.txt", cwd=d)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("k.txt:1: [private-key]", res.stdout)


if __name__ == "__main__":
    unittest.main()
