"""The CLI bootstrap preserves working tools and can preview a fresh machine."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POWERSHELL = shutil.which("powershell")


@unittest.skipUnless(os.name == "nt" and POWERSHELL, "Windows PowerShell required")
class CliBootstrap(unittest.TestCase):
    def run_installer(self, arguments, installed=False):
        with tempfile.TemporaryDirectory(prefix="profile-cli-test-") as directory:
            self.assertTrue(Path(directory).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()))
            stub = Path(directory) / "existing-cli.cmd"
            stub.write_text("@echo off\nexit /b 0\n", encoding="ascii")
            env = dict(
                os.environ,
                PROFILE_TEST_INSTALLER=str(ROOT / "vscode/install_cli.ps1"),
                PROFILE_TEST_EXISTING_CLI=str(stub),
                PROFILE_TEST_INSTALLED=str(int(installed)),
            )
            script = """
function global:Get-Command {
    [CmdletBinding()]
    param([string]$Name, [string]$CommandType, [switch]$All)
    if ($env:PROFILE_TEST_INSTALLED -eq '1') {
        [pscustomobject]@{ Source = $env:PROFILE_TEST_EXISTING_CLI }
    }
}
& $env:PROFILE_TEST_INSTALLER ARGUMENTS
""".replace("ARGUMENTS", arguments)
            return subprocess.run(
                [POWERSHELL, "-NoProfile", "-Command", script],
                capture_output=True,
                text=True,
                env=env,
                cwd=ROOT,
                timeout=30,
            )

    def test_preview_missing_tools_without_installing(self):
        result = self.run_installer("-WhatIf")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count("What if:"), 7, result.stdout)
        self.assertIn("RTK OSS 1.0.1", result.stdout)

    def test_check_only_reports_missing_tools_and_fails(self):
        result = self.run_installer("-CheckOnly")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count(": missing"), 7, result.stdout)
        self.assertNotIn("What if:", result.stdout)

    def test_existing_installations_are_preserved(self):
        result = self.run_installer("", installed=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count("installation kept"), 7, result.stdout)
        self.assertIn("hooks unchanged", result.stdout)


if __name__ == "__main__":
    unittest.main()
