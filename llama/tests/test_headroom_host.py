"""Offline regressions for the local Headroom host boundary and lifecycle."""

import asyncio
import importlib.util
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "synthetic-token-0123456789abcdef"  # secret-scan: allow - synthetic fixture (32 chars)


def load_host():
    spec = importlib.util.spec_from_file_location("host_under_test", ROOT / "headroom_host.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StartupContract(unittest.TestCase):
    def test_stock_proxy_and_token_arguments_are_not_used(self):
        startup = (ROOT / "start-local-lan.bat").read_text(encoding="utf-8-sig")
        self.assertNotIn("'proxy --host", startup, "stock Headroom exempts Docker Desktop loopback callers")
        self.assertNotIn("Bearer %HEADROOM_PROXY_TOKEN%", startup, "tokens must not enter curl process arguments")
        self.assertIn("headroom-service.ps1", startup)
        self.assertIn("exit /b %EXITCODE%", startup)

    def test_redirected_start_and_stop_keep_exit_status_without_timeout_noise(self):
        for filename, expected in (
            ("start-local-lan.bat", 0),
            ("start-local-lan.bat", 1),
            ("stop-local-lan.bat", 0),
            ("stop-local-lan.bat", 1),
        ):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as directory:
                source = (ROOT / filename).read_text(encoding="utf-8-sig")
                if filename.startswith("start"):
                    source = (
                        f"@echo off\nset EXITCODE={expected}\n"
                        "set TIMEOUT_EXE=%SystemRoot%\\System32\\timeout.exe\ngoto :end\n"
                        + source[source.index(":end\n") :]
                    )
                else:
                    source = source.replace(
                        'powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0headroom-service.ps1" -Action Stop',
                        f"cmd /c exit {expected}",
                    )
                    source = source.replace("taskkill /IM", "echo mocked /IM")
                script = Path(directory) / filename
                script.write_text(source, encoding="utf-8")
                result = subprocess.run(
                    ["cmd", "/d", "/c", str(script)], input="", capture_output=True, text=True, timeout=20, check=False
                )
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                self.assertEqual(result.stderr, "")
                if filename.startswith("stop") and expected:
                    self.assertNotIn("mocked /IM", result.stdout)

    def test_stop_targets_managed_proxy_without_generic_python_kill(self):
        stop = (ROOT / "stop-local-lan.bat").read_text(encoding="utf-8-sig")
        self.assertIn("headroom-service.ps1", stop)
        self.assertNotIn("taskkill /IM python", stop)


class AuthCallState(TypedDict):
    downstream: int
    read: int
    events: list[dict[str, object]]


class AuthBoundary(unittest.TestCase):
    def call(self, headers, method="POST", path="/v1/chat/completions", kind="http"):
        host = load_host()
        state: AuthCallState = {"downstream": 0, "read": 0, "events": []}

        async def downstream(scope, receive, send):
            state["downstream"] += 1
            await send({"type": "http.response.start", "status": 200})

        async def receive():
            state["read"] += 1
            return {"type": "http.request", "body": b"private prompt"}

        async def send(event):
            state["events"].append(event)

        app = host.StrictProxyAuth(downstream, "synthetic-token-0123456789abcdef")
        scope = {"type": kind, "method": method, "path": path, "headers": headers, "client": ("127.0.0.1", 1234)}
        asyncio.run(app(scope, receive, send))
        return state

    def test_loopback_missing_invalid_and_duplicate_tokens_do_not_reach_headroom(self):
        for headers in (
            [],
            [(b"authorization", b"Bearer invalid")],
            [
                (b"authorization", b"Bearer synthetic-token-0123456789abcdef"),
                (b"Authorization", b"Bearer synthetic-token-0123456789abcdef"),
            ],
        ):
            with self.subTest(headers=headers):
                state = self.call(headers)
                self.assertEqual(state["events"][0]["status"], 401)
                self.assertEqual((state["downstream"], state["read"]), (0, 0))
                self.assertNotIn("synthetic-token-0123456789abcdef", repr(state["events"]))

    def test_valid_bearer_and_only_get_health_delegate(self):
        self.assertEqual(self.call([(b"Authorization", b"bearer synthetic-token-0123456789abcdef")])["downstream"], 1)
        self.assertEqual(self.call([], "GET", "/health")["downstream"], 1)
        self.assertEqual(self.call([], "HEAD", "/health")["events"][0]["status"], 401)

    def test_websocket_denies_before_body(self):
        state = self.call([], kind="websocket")
        self.assertEqual(state["events"], [{"type": "websocket.close", "code": 4401}])
        self.assertEqual((state["downstream"], state["read"]), (0, 0))

    def test_short_or_non_printable_tokens_are_rejected(self):
        host = load_host()
        for token in ("", "x" * 31, "x" * 31 + " ", "synthetic-token"):
            with self.subTest(length=len(token)), self.assertRaises(ValueError):
                host.validate_token(token)
        self.assertEqual(host.validate_token("x" * 32), "x" * 32)

    def test_failed_auth_is_logged_by_ip_without_token_and_locks_out(self):
        host = load_host()
        now = [1000.0]
        state = {"downstream": 0}

        async def downstream(scope, receive, send):
            state["downstream"] += 1
            await send({"type": "http.response.start", "status": 200})

        async def receive():
            return {"type": "http.request", "body": b""}

        app = host.StrictProxyAuth(downstream, TOKEN, max_failures=3, window=60, clock=lambda: now[0])

        def request(token, ip="192.168.1.50"):
            events = []

            async def send(event):
                events.append(event)

            headers = [(b"authorization", b"Bearer " + token.encode())]
            scope = {"type": "http", "method": "POST", "path": "/v1/models", "headers": headers, "client": (ip, 5555)}
            asyncio.run(app(scope, receive, send))
            return events[0]

        with self.assertLogs("headroom_host.auth", "WARNING") as logs:
            for _ in range(3):
                self.assertEqual(request("wrong-guess")["status"], 401)
        output = " ".join(logs.output)
        self.assertIn("client=192.168.1.50", output)
        self.assertIn("auth lockout", output)
        self.assertNotIn("wrong-guess", output)
        self.assertNotIn("Bearer", output)
        self.assertEqual(app.failed_total, 3)
        locked = request(TOKEN)
        self.assertEqual(locked["status"], 429)
        self.assertIn((b"retry-after", b"60"), locked["headers"])
        self.assertEqual(state["downstream"], 0)
        self.assertEqual(request(TOKEN, ip="192.168.1.51")["status"], 200)
        now[0] += 61
        self.assertEqual(request(TOKEN)["status"], 200)
        self.assertEqual(state["downstream"], 2)


class LifecyclePolicy(unittest.TestCase):
    def powershell(self, body):
        with tempfile.TemporaryDirectory() as directory:
            state = str(Path(directory) / "headroom.pid.json").replace("'", "''")
            prelude = (
                ". '" + str(ROOT / "headroom-service.ps1") + "' -NoRun; "
                "$ErrorActionPreference='Stop'; $StatePath='" + state + "'; "
                "$LogDirectory='" + directory.replace("'", "''") + "'; "
            )
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", prelude + body],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def startup_scenario(self, scenario):
        self.powershell(
            "$StatePath=Join-Path ([IO.Path]::GetTempPath()) ('headroom-failure-unit-'+[guid]::NewGuid()+'.json'); "
            "[IO.File]::WriteAllText($StatePath,'existing-state'); "
            "$env:HEADROOM_PROXY_TOKEN='synthetic-token-0123456789abcdef'; "  # secret-scan: allow - synthetic fixture
            "$script:launched=$false; "
            "$script:killed=0; $script:stopped=0; $script:started=0; $script:saved=0; "
            "$created=[datetime]'2026-01-01T00:00:00Z'; "
            "$script:process=[pscustomobject]@{Id=84;ProcessId=84;Name='python.exe';"
            "CreationDate=$created;StartTime=$created;CommandLine=('python '+$ModulePath)}; "
            "$script:process | Add-Member ScriptMethod Kill {$script:killed++}; "
            "function Test-Path {return $true}; function New-Item {}; function Start-Sleep {}; "
            "function Start-Process {$script:started++;$script:launched=$true;return $script:process}; "
            "function Stop-Process {$script:stopped++}; "
            "function Get-PortProcess {if($script:launched){return $script:process};return $null}; "
            "function Get-CimInstance {return $script:process}; "
            "function Invoke-RestMethod {return @{service='headroom-proxy'}}; "
            "function Test-StrictAuth {return $true}; "
            "function Save-StateRecord {$script:saved++}; "
            + "try {"
            + scenario
            + "; if([IO.File]::ReadAllText($StatePath) -ne 'existing-state'){throw 'existing state changed'}"
            + "} finally {[IO.File]::Delete($StatePath)}"
        )

    def virtualenv_scenario(self, scenario):
        self.startup_scenario(
            "$script:launcher=$script:process; $script:childKilled=0; "
            "$script:child=[pscustomobject]@{Id=85;ProcessId=85;ParentProcessId=84;Handle=1;Name='python.exe';"
            "CreationDate=$created.AddSeconds(1);StartTime=$created.AddSeconds(1);"
            "CommandLine=('python '+$ModulePath)}; "
            "$script:child | Add-Member ScriptMethod Kill {$script:childKilled++}; "
            "$script:child | Add-Member ScriptMethod Dispose {}; "
            "function Get-CimInstance($ClassName,$Filter){"
            "if($Filter -like 'ParentProcessId*'){return $script:child};return $script:launcher}; "
            "function Get-Process {return $script:child}; "
            "function Get-PortProcess {if($script:launched){return $script:child};return $null}; " + scenario
        )

    def test_virtualenv_listener_child_is_recorded_instead_of_launcher(self):
        self.virtualenv_scenario(
            "$script:savedPid=0; function Save-StateRecord($Record){$script:saved++;$script:savedPid=$Record.pid}; "
            "Start-ManagedHeadroom; "
            "if($script:savedPid -ne 85 -or $script:started -ne 1 -or $script:killed -or $script:childKilled)"
            "{throw 'verified virtualenv listener was rejected or launcher recorded'}"
        )

    def test_virtualenv_readiness_timeout_cleans_up_child_and_launcher(self):
        self.virtualenv_scenario(
            "function Invoke-RestMethod {throw 'not ready'}; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:childKilled -ne 1 "
            "-or $script:stopped -or $script:saved){throw 'virtualenv readiness failure leaked child'}"
        )

    def test_virtualenv_auth_failure_cleans_up_child_and_launcher(self):
        self.virtualenv_scenario(
            "function Test-StrictAuth {return $false}; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:childKilled -ne 1 "
            "-or $script:stopped -or $script:saved){throw 'virtualenv auth failure leaked child'}"
        )

    def test_virtualenv_state_write_failure_cleans_up_child_and_launcher(self):
        self.virtualenv_scenario(
            "function Save-StateRecord {throw 'disk failure'}; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:childKilled -ne 1 "
            "-or $script:stopped){throw 'virtualenv state-write failure leaked child'}"
        )

    def test_virtualenv_child_with_another_parent_is_never_killed(self):
        self.virtualenv_scenario(
            "$script:child.ParentProcessId=99; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:childKilled "
            "-or $script:stopped -or $script:saved){throw 'another parent child changed process or state'}"
        )

    def test_virtualenv_reused_parent_pid_cannot_adopt_or_kill_child(self):
        self.virtualenv_scenario(
            "$script:launcher.CreationDate=$created.AddSeconds(2); "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:childKilled "
            "-or $script:stopped -or $script:saved){throw 'reused parent identity changed child or state'}"
        )

    def test_virtualenv_reused_child_pid_cannot_be_retained_or_killed(self):
        self.virtualenv_scenario(
            "$script:child.StartTime=$created.AddSeconds(2); "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:childKilled "
            "-or $script:stopped -or $script:saved){throw 'reused child identity changed process or state'}"
        )

    def test_virtualenv_foreign_child_invocation_is_never_killed(self):
        self.virtualenv_scenario(
            "$script:child.CommandLine='python unrelated.py'; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:childKilled "
            "-or $script:stopped -or $script:saved){throw 'foreign child invocation changed process or state'}"
        )

    def test_readiness_timeout_cleans_up_only_launched_process(self):
        self.startup_scenario(
            "function Invoke-RestMethod {throw 'not ready'}; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:stopped -or $script:saved)"
            "{throw 'readiness failure leaked process or changed state'}"
        )

    def test_state_write_failure_cleans_up_only_launched_process(self):
        self.startup_scenario(
            "function Save-StateRecord {throw 'disk failure'}; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:stopped)"
            "{throw 'state failure leaked process or stopped another process'}"
        )

    def test_auth_failure_cleans_up_without_publishing_state(self):
        self.startup_scenario(
            "function Test-StrictAuth {return $false}; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:stopped -or $script:saved)"
            "{throw 'auth failure changed state or leaked process'}"
        )

    def test_foreign_port_owner_after_launch_is_not_stopped_or_recorded(self):
        self.startup_scenario(
            "function Get-PortProcess {if($script:launched){return [pscustomobject]@{"
            "ProcessId=99;Name='python.exe';CreationDate=$created;CommandLine=('python '+$ModulePath)}}}; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:stopped -or $script:saved)"
            "{throw 'foreign port owner changed or launch leaked'}"
        )

    def test_reused_launch_pid_does_not_authorize_another_process(self):
        self.startup_scenario(
            "function Get-PortProcess {if($script:launched){return [pscustomobject]@{"
            "ProcessId=84;Name='python.exe';CreationDate=$created.AddSeconds(1);"
            "CommandLine=('python '+$ModulePath)}}}; "
            "$failed=$false;try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:killed -ne 1 -or $script:stopped -or $script:saved)"
            "{throw 'reused launch PID changed another process or state'}"
        )

    def test_state_publication_replaces_existing_record_without_temporary_debris(self):
        self.powershell(
            "[IO.File]::WriteAllText($StatePath,'existing-state'); "
            "Save-StateRecord @{pid=84;created='synthetic'}; "
            "$record=Get-StateRecord; "
            "if($record.pid -ne 84 -or @(Get-ChildItem $LogDirectory).Count -ne 1)"
            "{throw 'state publication failed or left temporary files'}"
        )

    def test_failed_state_serialization_preserves_previous_record(self):
        self.powershell(
            "[IO.File]::WriteAllText($StatePath,'existing-state'); "
            "function ConvertTo-Json {throw 'serialization failure'}; "
            "$failed=$false;try{Save-StateRecord @{pid=84}}catch{$failed=$true}; "
            "if(-not $failed -or [IO.File]::ReadAllText($StatePath) -ne 'existing-state' "
            "-or @(Get-ChildItem $LogDirectory).Count -ne 1){throw 'state changed after serialization failure'}"
        )

    def test_secure_managed_proxy_reuse_has_no_launch_stop_or_state_write(self):
        self.startup_scenario(
            "$script:launched=$true; "
            "function Get-StateRecord {return @{pid=84;created=$created.ToUniversalTime().ToString('o')}}; "
            "Start-ManagedHeadroom; Start-ManagedHeadroom; "
            "if($script:started -or $script:killed -or $script:stopped -or $script:saved)"
            "{throw 'secure reuse changed services or state'}"
        )

    def test_reused_pid_or_foreign_module_is_never_stopped(self):
        self.powershell(
            "$record=@{pid=42;created='2026-01-01T00:00:00.0000000Z'}; "
            "$p=[pscustomobject]@{ProcessId=42;CreationDate=[datetime]'2026-02-01Z';"
            "CommandLine='python unrelated.py';Name='python.exe'}; "
            "if(Test-ManagedIdentity $record $p){throw 'foreign process accepted'}"
        )

    def test_unauthenticated_models_are_not_treated_as_a_secure_running_proxy(self):
        self.powershell(
            "function Get-ModelStatus($Headers){return 200}; "
            "if(Test-StrictAuth 'synthetic-token-0123456789abcdef'){throw 'unauthenticated proxy accepted'}"
        )

    def test_matching_pid_creation_and_module_identity_can_be_managed(self):
        self.powershell(
            "$created=[datetime]'2026-01-01T00:00:00Z'; "
            "$record=@{pid=42;created=$created.ToUniversalTime().ToString('o')}; "
            "$p=[pscustomobject]@{ProcessId=42;CreationDate=$created;Name='python.exe';"
            "CommandLine=('python '+$ModulePath)}; "
            "if(-not (Test-ManagedIdentity $record $p)){throw 'managed identity denied'}"
        )

    def test_quoted_python_and_module_path_with_spaces_can_be_managed(self):
        self.powershell(
            r"$ModulePath='C:\Program Files\Local AI\headroom_host.py'; "
            "$created=[datetime]'2026-01-01T00:00:00Z'; "
            "$record=@{pid=42;created=$created.ToUniversalTime().ToString('o')}; "
            "$p=[pscustomobject]@{ProcessId=42;CreationDate=$created;Name='python.exe';"
            r"CommandLine=([char]34+'C:\Program Files\Python\python.exe'+[char]34+' '+[char]34+$ModulePath+[char]34)}; "
            "if(-not (Test-ManagedIdentity $record $p)){throw 'quoted managed identity denied'}; "
            "$p.CommandLine='python '+$ModulePath; "
            "if(Test-ManagedIdentity $record $p){throw 'unquoted split path accepted'}"
        )

    def test_start_never_changes_an_unrecognized_service(self):
        self.powershell(
            "$env:HEADROOM_PROXY_TOKEN='synthetic-token-0123456789abcdef'; "  # secret-scan: allow - synthetic fixture
            "$script:stopped=0; $script:started=0; "
            "function Get-PortProcess {return [pscustomobject]@{ProcessId=42;Name='python.exe';"
            "ExecutablePath='C:/other/python.exe';CommandLine='python unrelated.py'}}; "
            "function Invoke-RestMethod {return @{service='headroom-proxy'}}; "
            "function New-Item {}; function Test-Path {return $true}; "
            "function Stop-Process {$script:stopped++}; function Start-Process {$script:started++}; "
            "$failed=$false; try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:stopped -or $script:started){throw 'foreign service changed'}"
        )

    def test_stop_never_changes_a_reused_pid_or_state_file(self):
        self.powershell(
            "$script:stopped=0; $script:removed=0; "
            "function Get-StateRecord {return @{pid=42;created='old'}}; "
            "function Get-CimInstance {return [pscustomobject]@{ProcessId=42;Name='python.exe';"
            "CreationDate=[datetime]'2026-01-01T00:00:00Z';CommandLine='python unrelated.py'}}; "
            "function Stop-Process {$script:stopped++}; function Remove-Item {$script:removed++}; "
            "$failed=$false; try{Stop-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:stopped -or $script:removed){throw 'stale identity mutated state'}"
        )

    def test_stop_rejects_module_path_in_another_program_arguments_without_state_change(self):
        self.powershell(
            "$created=[datetime]'2026-01-01T00:00:00Z'; $script:stopped=0; $script:removed=0; "
            "$script:foreignCommands=@(('python unrelated.py --reference '+[char]34+$ModulePath+[char]34),"
            "('python '+[char]34+$ModulePath+'.bak'+[char]34),"
            "('python -c '+[char]34+'print('+[char]39+$ModulePath+[char]39+')'+[char]34)); "
            "function Get-StateRecord {return @{pid=42;created=$created.ToUniversalTime().ToString('o')}}; "
            "function Get-CimInstance {return [pscustomobject]@{ProcessId=42;Name='python.exe';"
            "CreationDate=$created;CommandLine=$script:foreignCommand}}; "
            "function Stop-Process {$script:stopped++}; function Remove-Item {$script:removed++}; "
            "foreach($script:foreignCommand in $script:foreignCommands){"
            "$failed=$false; try{Stop-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:stopped -or $script:removed){throw 'foreign invocation changed state'}}"
        )

    def test_start_rejects_legacy_proxy_names_in_another_program_arguments(self):
        self.powershell(
            "$env:HEADROOM_PROXY_TOKEN='synthetic-token-0123456789abcdef'; "  # secret-scan: allow - synthetic fixture
            "$script:stopped=0; $script:started=0; "
            "$script:foreignCommands=@('python unrelated.py --reference headroom.exe',"
            "'python unrelated.py --reference headroom.proxy.server',"
            "'python unrelated.py --reference -m tools.headroom_host'); "
            "function Get-PortProcess {return [pscustomobject]@{ProcessId=42;Name='python.exe';"
            r"ExecutablePath=($env:APPDATA+'\uv\python\python.exe');CommandLine=$script:foreignCommand}}; "
            "function Invoke-RestMethod {return @{service='headroom-proxy'}}; "
            "function New-Item {}; function Test-Path {return $true}; "
            "function Stop-Process {$script:stopped++}; function Start-Process {$script:started++}; "
            "foreach($script:foreignCommand in $script:foreignCommands){"
            "$failed=$false; try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:stopped -or $script:started){throw 'foreign invocation changed services'}}"
        )

    def test_short_runtime_token_fails_before_any_service_change(self):
        self.powershell(
            "$env:HEADROOM_PROXY_TOKEN='synthetic-token'; "  # secret-scan: allow - synthetic fixture (15 chars)
            "$failed=$false; try{Get-RuntimeToken | Out-Null}catch{$failed=$true}; "
            "if(-not $failed){throw 'short token accepted'}"
        )

    def test_runtime_token_is_not_expanded_by_cmd(self):
        self.powershell(
            "$env:HEADROOM_PROXY_TOKEN='synthetic!keep!0123456789abcdefg'; "  # secret-scan: allow - synthetic fixture
            "if((Get-RuntimeToken) -cne 'synthetic!keep!0123456789abcdefg'){throw 'token was changed'}"
        )

    def test_insecure_existing_proxy_is_replaced_and_new_pid_is_recorded(self):
        self.powershell(
            "$env:HEADROOM_PROXY_TOKEN='synthetic-token-0123456789abcdef'; "  # secret-scan: allow - synthetic fixture
            "$script:old=$true; "
            "$script:stopped=@(); $script:started=0; "
            "$StatePath=Join-Path ([IO.Path]::GetTempPath()) ('headroom-unit-'+[guid]::NewGuid()+'.json'); "
            "$created=[datetime]'2026-01-01T00:00:00Z'; "
            "function Get-PortProcess {if($script:old){return [pscustomobject]@{ProcessId=42;"
            r"Name='python.exe';ExecutablePath=($env:APPDATA+'\uv\python\python.exe');"
            "CommandLine='python headroom.exe proxy'}}; return [pscustomobject]@{ProcessId=84;"
            "Name='python.exe';CreationDate=$created;CommandLine=('python '+$ModulePath)}}; "
            "function Get-ModelStatus($Headers){"
            "if($script:old -or $Headers.Authorization -eq 'Bearer synthetic-token-0123456789abcdef'){return 200}; "
            "return 401}; "
            "function Get-StateRecord {return $null}; "
            "function Invoke-RestMethod {return @{service='headroom-proxy'}}; "
            "function Stop-Process($Id){$script:stopped+= $Id}; function Start-Sleep {}; "
            "function Get-CimInstance {return Get-PortProcess}; "
            "function New-Item {}; function Start-Process {$script:started++;$script:old=$false;"
            "return [pscustomobject]@{Id=84;StartTime=$created}}; "
            "try{if(Test-StrictAuth 'synthetic-token-0123456789abcdef'){throw 'insecure fixture accepted'}; "
            "Start-ManagedHeadroom; $saved=Get-Content -Raw $StatePath|ConvertFrom-Json; "
            "if($script:stopped.Count -ne 1 -or $script:stopped[0] -ne 42 "
            "-or $script:started -ne 1 -or $saved.pid -ne 84){throw 'incorrect replacement'}} "
            "finally{if(Test-Path $StatePath){Remove-Item -LiteralPath $StatePath}}"
        )

    def test_creation_time_guard_rejects_pid_reuse_even_for_same_module(self):
        self.powershell(
            "$created=[datetime]'2026-01-01T00:00:00Z'; "
            "$record=@{pid=42;created='older-process'}; "
            "$p=[pscustomobject]@{ProcessId=42;CreationDate=$created;Name='python.exe';"
            "CommandLine=('python '+$ModulePath)}; "
            "if(Test-ManagedIdentity $record $p){throw 'reused PID accepted'}"
        )

    def test_trailing_newline_token_is_rejected_before_service_discovery(self):
        self.powershell(
            '$env:HEADROOM_PROXY_TOKEN="synthetic-token-0123456789abcdef`n"; '  # secret-scan: allow - synthetic fixture
            "$script:discovered=0; $script:started=0; "
            "function Get-PortProcess {$script:discovered++;return $null}; "
            "function Start-Process {$script:started++}; function New-Item {}; "
            "function Invoke-RestMethod {return @{service='headroom-proxy'}}; "
            "$failed=$false; try{Start-ManagedHeadroom}catch{$failed=$true}; "
            "if(-not $failed -or $script:discovered -or $script:started)"
            "{throw 'invalid credentials reached lifecycle'}"
        )


class Conn:
    """One fake ASGI connection: replays a body, then waits for an injected disconnect."""

    def __init__(self, path="/v1/chat/completions", headers=(), ip="10.0.0.1", method="POST"):
        self.scope = {"type": "http", "method": method, "path": path, "headers": list(headers), "client": (ip, 1)}
        self.events = []
        self.inbox = asyncio.Queue()
        self.sent_body = False

    async def receive(self):
        if not self.sent_body:
            self.sent_body = True
            return {"type": "http.request", "body": b"{}", "more_body": False}
        return await self.inbox.get()

    async def send(self, event):
        self.events.append(event)

    def disconnect(self):
        self.inbox.put_nowait({"type": "http.disconnect"})

    @property
    def status(self):
        return next((e["status"] for e in self.events if e["type"] == "http.response.start"), None)

    def header(self, name):
        start = next(e for e in self.events if e["type"] == "http.response.start")
        return dict(start["headers"]).get(name)


async def settle(times=5):
    for _ in range(times):
        await asyncio.sleep(0)


class AdmissionQueueGate(unittest.TestCase):
    def gate(self, app=None, **options):
        host = load_host()
        self.order = []
        self.release = {}
        self.cancelled = []

        async def inner(scope, receive, send):
            tag = dict(scope["headers"]).get(b"x-tag", b"?").decode()
            self.order.append(tag)
            gate = self.release.setdefault(tag, asyncio.Event())
            try:
                await send({"type": "http.response.start", "status": 200, "headers": []})
                await gate.wait()
                await send({"type": "http.response.body", "body": b"ok"})
            except asyncio.CancelledError:
                self.cancelled.append(tag)
                raise

        return host.AdmissionQueue(app or inner, **options)

    def start(self, queue, tag, priority=None, ip="10.0.0.1", client_id=None):
        headers = [(b"x-tag", tag.encode())]
        if priority:
            headers.append((b"x-priority", priority.encode()))
        if client_id:
            headers.append((b"x-client-id", client_id.encode()))
        conn = Conn(headers=headers, ip=ip)
        conn.task = asyncio.create_task(queue(conn.scope, conn.receive, conn.send))
        return conn

    def let(self, tag):
        self.release.setdefault(tag, asyncio.Event()).set()

    def test_non_inference_requests_bypass_the_gate(self):
        async def scenario():
            queue = self.gate(slots=1)
            first = self.start(queue, "first")
            await settle()
            for path, method in (("/v1/models", "GET"), ("/v1/messages/count_tokens", "POST")):
                conn = Conn(path=path, headers=[(b"x-tag", path.encode())], method=method)
                self.let(path)
                await queue(conn.scope, conn.receive, conn.send)
                self.assertEqual(conn.status, 200)
            self.assertEqual(queue.active, 1)
            self.let("first")
            await first.task

        asyncio.run(scenario())

    def test_websocket_inference_is_refused_and_status_is_served(self):
        async def scenario():
            queue = self.gate()
            events = []

            async def send(event):
                events.append(event)

            await queue({"type": "websocket", "path": "/v1/responses", "headers": []}, None, send)
            self.assertEqual(events, [{"type": "websocket.close", "code": 4403}])
            conn = Conn(path="/queue/status", method="GET")
            await queue(conn.scope, conn.receive, conn.send)
            self.assertEqual(conn.status, 200)
            self.assertIn(b'"queued": 0', conn.events[1]["body"])

        asyncio.run(scenario())

    def test_priority_orders_the_queue_and_wait_header_is_set(self):
        async def scenario():
            queue = self.gate(slots=1)
            holder = self.start(queue, "holder", ip="10.0.0.9")
            await settle()
            waiting = [
                self.start(queue, "low", "low", ip="10.0.0.2"),
                self.start(queue, "normal", None, ip="10.0.0.3"),
                self.start(queue, "high", "high", ip="10.0.0.4"),
            ]
            await settle()
            self.assertEqual(queue.status()["queued_by_priority"], {"high": 1, "normal": 1, "low": 1})
            for tag in ("holder", "high", "normal", "low"):
                self.let(tag)
            await asyncio.gather(holder.task, *(c.task for c in waiting))
            self.assertEqual(self.order, ["holder", "high", "normal", "low"])
            self.assertIsNotNone(waiting[0].header(b"x-queue-wait-ms"))
            self.assertEqual(queue.active, 0)

        asyncio.run(scenario())

    def test_old_low_priority_request_is_not_starved(self):
        async def scenario():
            now = [0.0]
            queue = self.gate(slots=1, clock=lambda: now[0], aging=60.0)
            holder = self.start(queue, "holder", ip="10.0.0.9")
            await settle()
            low = self.start(queue, "low", "low", ip="10.0.0.2")
            await settle()
            now[0] = 200.0
            high = self.start(queue, "high", "high", ip="10.0.0.3")
            await settle()
            for tag in ("holder", "low", "high"):
                self.let(tag)
            await asyncio.gather(holder.task, low.task, high.task)
            self.assertEqual(self.order, ["holder", "low", "high"])

        asyncio.run(scenario())

    def test_one_client_burst_interleaves_with_others(self):
        async def scenario():
            queue = self.gate(slots=1, clock=lambda: 0.0, spacing=30.0)
            holder = self.start(queue, "holder", ip="10.0.0.9")
            await settle()
            conns = [
                self.start(queue, "a1", ip="10.0.0.2"),
                self.start(queue, "a2", ip="10.0.0.2"),
                self.start(queue, "b1", ip="10.0.0.3"),
            ]
            await settle()
            for tag in ("holder", "a1", "a2", "b1"):
                self.let(tag)
            await asyncio.gather(holder.task, *(c.task for c in conns))
            self.assertEqual(self.order, ["holder", "a1", "b1", "a2"])

        asyncio.run(scenario())

    def test_full_queue_and_client_cap_reject_with_retry_after(self):
        async def scenario():
            queue = self.gate(slots=1, max_depth=2, per_client=1)
            holder = self.start(queue, "holder", ip="10.0.0.9")
            await settle()
            first = self.start(queue, "q1", ip="10.0.0.2")
            same_client = self.start(queue, "q1b", ip="10.0.0.2")
            second = self.start(queue, "q2", ip="10.0.0.3")
            overflow = self.start(queue, "q3", ip="10.0.0.4")
            await settle()
            self.assertEqual(same_client.status, 429)
            self.assertEqual(overflow.status, 503)
            for conn in (same_client, overflow):
                self.assertGreaterEqual(int(conn.header(b"retry-after")), 1)
            self.assertEqual(queue.counters["rejected"], 2)
            for tag in ("holder", "q1", "q2"):
                self.let(tag)
            await asyncio.gather(holder.task, first.task, second.task, same_client.task, overflow.task)
            self.assertEqual(queue.active, 0)

        asyncio.run(scenario())

    def test_docker_clients_sharing_an_ip_are_separated_by_client_id(self):
        async def scenario():
            queue = self.gate(slots=1, per_client=1)
            holder = self.start(queue, "holder", ip="172.17.0.1", client_id="x")
            await settle()
            one = self.start(queue, "one", ip="172.17.0.1", client_id="a")
            two = self.start(queue, "two", ip="172.17.0.1", client_id="b")
            await settle()
            self.assertEqual(queue.status()["queued"], 2)
            for tag in ("holder", "one", "two"):
                self.let(tag)
            await asyncio.gather(holder.task, one.task, two.task)

        asyncio.run(scenario())

    def test_wait_timeout_returns_503_and_leaves_the_queue_clean(self):
        async def scenario():
            queue = self.gate(slots=1, max_wait=0.05)
            holder = self.start(queue, "holder", ip="10.0.0.9")
            await settle()
            late = self.start(queue, "late", ip="10.0.0.2")
            await late.task
            self.assertEqual(late.status, 503)
            self.assertEqual((queue.status()["queued"], queue.counters["timed_out"]), (0, 1))
            self.let("holder")
            await holder.task
            self.assertNotIn("late", self.order)
            self.assertEqual(queue.active, 0)

        asyncio.run(scenario())

    def test_disconnect_while_queued_never_takes_a_slot(self):
        async def scenario():
            queue = self.gate(slots=1)
            holder = self.start(queue, "holder", ip="10.0.0.9")
            await settle()
            gone = self.start(queue, "gone", ip="10.0.0.2")
            await settle()
            gone.disconnect()
            await gone.task
            self.assertEqual((queue.status()["queued"], queue.active), (0, 1))
            self.let("holder")
            await holder.task
            self.assertEqual((self.order, queue.active), (["holder"], 0))

        asyncio.run(scenario())

    def test_mid_stream_disconnect_cancels_upstream_and_frees_the_slot(self):
        async def scenario():
            queue = self.gate(slots=1)
            streaming = self.start(queue, "stream", ip="10.0.0.2")
            await settle()
            waiting = self.start(queue, "next", ip="10.0.0.3")
            await settle()
            streaming.disconnect()
            await streaming.task
            self.assertEqual(self.cancelled, ["stream"])
            await settle()
            self.assertEqual(self.order, ["stream", "next"])
            self.let("next")
            await waiting.task
            self.assertEqual(queue.active, 0)

        asyncio.run(scenario())

    def test_inner_error_releases_the_slot(self):
        async def scenario():
            async def broken(scope, receive, send):
                raise RuntimeError("boom")

            queue = self.gate(broken, slots=1)
            conn = Conn()
            with self.assertRaises(RuntimeError):
                await queue(conn.scope, conn.receive, conn.send)
            self.assertEqual(queue.active, 0)

        asyncio.run(scenario())

    def test_slot_granted_to_a_cancelled_waiter_is_handed_back(self):
        async def scenario():
            queue = self.gate()
            lease = await queue.acquire("a", 1)
            waiter = asyncio.create_task(queue.acquire("b", 1))
            await settle()
            lease.release()
            waiter.cancel()  # grant already made, task not yet resumed
            with self.assertRaises(asyncio.CancelledError):
                await waiter
            self.assertEqual((queue.active, len(queue.waiters)), (0, 0))
            lease.release()  # idempotent
            self.assertEqual(queue.active, 0)

        asyncio.run(scenario())

    def test_oversized_body_is_rejected_before_queueing(self):
        async def scenario():
            queue = self.gate(max_body=1)
            conn = Conn()
            await queue(conn.scope, conn.receive, conn.send)
            self.assertEqual((conn.status, queue.active), (413, 0))

        asyncio.run(scenario())

    def test_invalid_limits_and_env_are_rejected(self):
        host = load_host()
        with self.assertRaises(ValueError):
            host.AdmissionQueue(None, slots=0)
        with (
            unittest.mock.patch.dict("os.environ", {"HEADROOM_QUEUE_SLOTS": "many"}),
            self.assertRaises(ValueError),
        ):
            host._env_number("HEADROOM_QUEUE_SLOTS", 1, int)


class UpstreamAuthAndListeners(unittest.TestCase):
    def test_upstream_key_is_added_only_for_the_upstream_origin(self):
        host = load_host()
        hook = host.upstream_auth_hook("http://127.0.0.1:8090/v1", TOKEN)

        def request(url):
            scheme, rest = url.split("://")
            hostport = rest.split("/")[0]
            name, port = hostport.split(":")
            req = unittest.mock.Mock()
            req.url.scheme, req.url.host, req.url.port = scheme, name, int(port)
            req.headers = {}
            asyncio.run(hook(req))
            return req.headers

        self.assertEqual(request("http://127.0.0.1:8090/v1/models"), {"Authorization": "Bearer " + TOKEN})
        for other in ("http://127.0.0.1:11434/v1/models", "https://127.0.0.1:8090/v1", "http://10.0.0.9:8090/v1"):
            with self.subTest(other=other):
                self.assertEqual(request(other), {})

    def test_listeners_default_http_on_all_interfaces(self):
        host = load_host()
        self.assertEqual(host.listeners({}), [("0.0.0.0", 8787, {})])

    def test_listeners_tls_needs_both_loadable_files(self):
        host = load_host()
        for env in ({"HEADROOM_TLS_CERT": "c.pem"}, {"HEADROOM_TLS_KEY": "k.pem"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                host.listeners(env)
        with self.assertRaises(ValueError):
            host.listeners({"HEADROOM_TLS_CERT": "missing.pem", "HEADROOM_TLS_KEY": "missing.pem"})

    def test_listeners_tls_serves_lan_https_and_loopback_http(self):
        host = load_host()
        with unittest.mock.patch.object(host.ssl, "create_default_context"):
            binds = host.listeners({"HEADROOM_TLS_CERT": "c.pem", "HEADROOM_TLS_KEY": "k.pem"})
        self.assertEqual(
            binds,
            [("127.0.0.1", 8787, {}), ("0.0.0.0", 8443, {"ssl_certfile": "c.pem", "ssl_keyfile": "k.pem"})],
        )


class QueueWiring(unittest.TestCase):
    def test_start_script_ties_llama_parallelism_to_queue_slots(self):
        startup = (ROOT / "start-local-lan.bat").read_text(encoding="utf-8-sig")
        self.assertIn("-np %PARALLEL%", startup)
        self.assertIn('set "HEADROOM_QUEUE_SLOTS=%PARALLEL%"', startup)


if __name__ == "__main__":
    unittest.main()
