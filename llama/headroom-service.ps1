param(
    [ValidateSet('Start','Stop','Validate')][string]$Action = 'Start',
    [switch]$NoRun
)
$ErrorActionPreference = 'Stop'
$ModulePath = Join-Path $PSScriptRoot 'headroom_host.py'
$LogDirectory = Join-Path $env:LOCALAPPDATA 'local-ai'
$StatePath = Join-Path $LogDirectory 'headroom.pid.json'
$HeadroomPython = $env:HEADROOM_PYTHON
if (-not $HeadroomPython) { $HeadroomPython = Join-Path $env:APPDATA 'uv\tools\headroom-ai\Scripts\python.exe' }

function Get-RuntimeToken {
    $token = $env:HEADROOM_PROXY_TOKEN
    if (-not $token) { $token = [Environment]::GetEnvironmentVariable('HEADROOM_PROXY_TOKEN','User') }
    if (-not $token -or $token -cnotmatch '\A[\x21-\x7e]{32,}\z') { throw 'HEADROOM_PROXY_TOKEN must be supplied (32+ printable chars); no services changed' }
    $env:HEADROOM_PROXY_TOKEN = $token
    return $token
}

function Get-PortProcess {
    $owners = @(Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -eq 8787 -and $_.OwningProcess -gt 0 } | Select-Object -ExpandProperty OwningProcess -Unique)
    if ($owners.Count -gt 1) { throw 'Ambiguous Headroom port ownership; no process changed' }
    if ($owners.Count -eq 0) { return $null }
    return Get-CimInstance Win32_Process -Filter "ProcessId = $($owners[0])"
}

function Test-PythonInvocation($Process, [string]$ArgumentsPattern) {
    if (-not $Process -or $Process.Name -ne 'python.exe' -or -not $Process.CommandLine) { return $false }
    # Match the invocation after argv[0], never a path/name mentioned in another program's arguments.
    return $Process.CommandLine -match ('\A(?:"[^"]+"|[^\s"]+)\s+' + $ArgumentsPattern + '\s*\z')
}

function Test-ModuleProcess($Process) {
    $pathPattern = [regex]::Escape($ModulePath)
    $invocation = '"' + $pathPattern + '"'
    if ($ModulePath -notmatch '\s') { $invocation += '|' + $pathPattern }
    return Test-PythonInvocation $Process ('(?:' + $invocation + ')')
}

function Test-ManagedIdentity($Record, $Process) {
    if (-not (Test-ModuleProcess $Process) -or [int]$Record.pid -ne [int]$Process.ProcessId) { return $false }
    return $Record.created -eq $Process.CreationDate.ToUniversalTime().ToString('o')
}

function Test-RecognizedHeadroom($Process) {
    if (Test-ModuleProcess $Process) { return $true }
    if (-not $Process -or $Process.ExecutablePath -notlike "$env:APPDATA\uv\*") { return $false }
    $legacy = '(?:-m\s+(?:headroom\.proxy\.server|tools\.headroom_host)|(?:"[^"]*[\\/]headroom\.exe"|[^\s"]*[\\/]headroom\.exe|headroom\.exe)\s+proxy)(?:\s+.*)?'
    return Test-PythonInvocation $Process $legacy
}

function Get-ModelStatus($Headers) {
    try {
        return [int](Invoke-WebRequest -Uri 'http://127.0.0.1:8787/v1/models' -Headers $Headers -UseBasicParsing -TimeoutSec 5 -MaximumRedirection 0).StatusCode
    } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return 0
    }
}

function Test-StrictAuth([string]$Token) {
    $valid = Get-ModelStatus @{Authorization = "Bearer $Token"}
    $missing = Get-ModelStatus @{}
    $invalid = Get-ModelStatus @{Authorization = 'Bearer intentionally-invalid-startup-probe'}
    return $valid -eq 200 -and $missing -in @(401,403) -and $invalid -in @(401,403)
}

function Get-StateRecord {
    if (Test-Path -LiteralPath $StatePath) { return Get-Content -LiteralPath $StatePath -Raw | ConvertFrom-Json }
    return $null
}

function Stop-ManagedHeadroom {
    $record = Get-StateRecord
    if (-not $record) {
        if (Get-PortProcess) { throw 'Headroom is unmanaged; refusing an unverified stop. Use Start to adopt a verified proxy first.' }
        Write-Output '[--] Headroom was not running'
        return
    }
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $([int]$record.pid)"
    if (-not $process) {
        if (Get-PortProcess) { throw 'Recorded Headroom exited but port is now unmanaged; no service stopped' }
        Remove-Item -LiteralPath $StatePath
        Write-Output '[--] Recorded Headroom already exited'
        return
    }
    if (-not (Test-ManagedIdentity $record $process)) { throw 'Headroom PID identity changed; no process stopped' }
    Stop-Process -Id $process.ProcessId
    Remove-Item -LiteralPath $StatePath
    Write-Output '[ok] Managed Headroom stopped'
}

function Save-StateRecord($Record) {
    $temporaryPath = $StatePath + '.' + [guid]::NewGuid() + '.tmp'
    try {
        [IO.File]::WriteAllText($temporaryPath, ($Record | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
        if ([IO.File]::Exists($StatePath)) { [IO.File]::Replace($temporaryPath, $StatePath, [NullString]::Value) }
        else { [IO.File]::Move($temporaryPath, $StatePath) }
    } finally {
        if ([IO.File]::Exists($temporaryPath)) { [IO.File]::Delete($temporaryPath) }
    }
}

function Test-ProcessHandleIdentity($Handle, $Process) {
    # CIM creation times have microsecond precision; the retained handle must identify that same process.
    return $Process -and $Process.ProcessId -eq $Handle.Id -and
        $Process.CreationDate.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.ffffff') -eq $Handle.StartTime.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.ffffff')
}

function Get-LaunchedHeadroomChild($Launched) {
    if ($Launched.HasExited) { return $null }
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId = $($Launched.Id)"
    if (-not (Test-ModuleProcess $parent) -or -not (Test-ProcessHandleIdentity $Launched $parent)) { return $null }
    $children = @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $($Launched.Id)")
    foreach ($candidate in $children) {
        if (-not (Test-ModuleProcess $candidate) -or $candidate.ParentProcessId -ne $Launched.Id -or
            $candidate.CreationDate -lt $parent.CreationDate) { continue }
        $child = Get-Process -Id $candidate.ProcessId -ErrorAction Stop
        $null = $child.Handle # Open and retain the child handle before checking identity or performing cleanup.
        if ((Test-ProcessHandleIdentity $child $candidate) -and -not $Launched.HasExited) { return $child }
        $child.Dispose()
    }
    return $null
}

function Start-ManagedHeadroom {
    $token = Get-RuntimeToken # secret-scan: allow - reads runtime environment, not a literal
    if (-not (Test-Path -LiteralPath $HeadroomPython)) { throw 'Headroom Python missing; install headroom-ai[proxy,code] with uv or set HEADROOM_PYTHON' }
    $process = Get-PortProcess
    if ($process) {
        $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8787/health' -TimeoutSec 5
        if ($health.service -ne 'headroom-proxy' -or -not (Test-RecognizedHeadroom $process)) { throw 'Port 8787 owner is not a verified Headroom process; no process changed' }
        $record = Get-StateRecord
        if ($record -and (Test-ManagedIdentity $record $process) -and (Test-StrictAuth $token)) {
            Write-Output '[ok] Managed Headroom and missing/invalid token rejection verified'
            return
        }
        Write-Output '[..] Replacing identified unmanaged or insecure Headroom proxy only'
        Stop-Process -Id $process.ProcessId
        Start-Sleep -Milliseconds 500
    }
    New-Item -ItemType Directory -Force -Path $LogDirectory | Out-Null
    # Optional LAN HTTPS (headroom_host.listeners): pick up User-scope settings a stale session lacks.
    foreach ($name in 'HEADROOM_TLS_CERT','HEADROOM_TLS_KEY') {
        if (-not [Environment]::GetEnvironmentVariable($name)) {
            $value = [Environment]::GetEnvironmentVariable($name,'User')
            if ($value) { [Environment]::SetEnvironmentVariable($name, $value) }
        }
    }
    $arguments = '"' + $ModulePath + '"'
    $launched = Start-Process -FilePath $HeadroomPython -ArgumentList $arguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $LogDirectory 'headroom.out.log') -RedirectStandardError (Join-Path $LogDirectory 'headroom.log')
    $child = $null
    try {
        $ready = $false
        for ($attempt=0; $attempt -lt 90; $attempt++) {
            if (-not $child) { $child = Get-LaunchedHeadroomChild $launched }
            try {
                $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8787/health' -TimeoutSec 2
                if ($health.service -eq 'headroom-proxy') { $ready = $true; break }
            } catch {}
            Start-Sleep -Seconds 1
        }
        if (-not $child) { $child = Get-LaunchedHeadroomChild $launched }
        $process = Get-PortProcess
        $listener = if ($child) { $child } else { $launched }
        if (-not $ready -or -not (Test-ModuleProcess $process) -or -not (Test-ProcessHandleIdentity $listener $process)) {
            throw 'Managed Headroom did not start; inspect local-ai/headroom.log'
        }
        if (-not (Test-StrictAuth $token)) { throw 'Headroom token checks failed; new managed proxy stopped' }
        $record = @{pid=[int]$process.ProcessId; created=$process.CreationDate.ToUniversalTime().ToString('o')}
        Save-StateRecord $record
    } catch {
        # A virtualenv launcher can own a separate Python child, even before its port is ready.
        try {
            if (-not $child) { $child = Get-LaunchedHeadroomChild $launched }
            if ($child -and -not $child.HasExited) { $child.Kill() }
        } finally {
            if (-not $launched.HasExited) { $launched.Kill() }
        }
        throw
    }
    Write-Output '[ok] Headroom ready: valid token accepted; missing and invalid tokens rejected'
}

if ($NoRun) { return }
try {
    if ($Action -eq 'Validate') { $null = Get-RuntimeToken }
    elseif ($Action -eq 'Start') { Start-ManagedHeadroom } else { Stop-ManagedHeadroom }
    exit 0
} catch {
    $message = 'Check service ownership, runtime settings and local-ai/headroom.log; no unrelated process was changed.'
    if ($_.Exception.Message -match '^(HEADROOM_PROXY_TOKEN|Headroom Python missing|Ambiguous Headroom|Port 8787 owner|Headroom PID identity|Recorded Headroom|Managed Headroom|Headroom token|Headroom is unmanaged)') { $message = $_.Exception.Message }
    Write-Output ("[FAIL] Headroom lifecycle: " + $message)
    exit 1
}
