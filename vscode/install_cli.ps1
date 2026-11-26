[CmdletBinding(SupportsShouldProcess)]
param([switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'cli-packages.json') -Raw | ConvertFrom-Json
$rtkRelease = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'rtk-release.json') -Raw | ConvertFrom-Json
$commands = @{
    'Git.Git' = 'git'
    'BurntSushi.ripgrep.MSVC' = 'rg'
    'Anthropic.ClaudeCode' = 'claude'
    'OpenAI.Codex' = 'codex'
    'GitHub.cli' = 'gh'
    'astral-sh.uv' = 'uv'
}

# Include newly installed tools without requiring the caller to restart first.
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
    [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:Path
$missing = @()

function Find-Cli([string]$Name) {
    Get-Command -Name $Name -CommandType Application -All -ErrorAction SilentlyContinue |
        Where-Object { $Name -ne 'rg' -or $_.Source -notmatch '\\(?:\.codex|Microsoft VS Code)\\' } |
        Select-Object -First 1
}

foreach ($source in $manifest.Sources) {
    foreach ($package in $source.Packages) {
        $id = $package.PackageIdentifier
        if (-not $commands.ContainsKey($id)) { throw "Unknown CLI package: $id" }
        $command = $commands[$id]
        if (Find-Cli $command) {
            Write-Host "${command}: existing installation kept"
        } elseif ($CheckOnly) {
            $missing += $command
            Write-Host "${command}: missing"
        } elseif ($PSCmdlet.ShouldProcess($id, 'Install missing CLI with WinGet')) {
            $winget = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\winget.exe'
            if (-not (Test-Path -LiteralPath $winget)) { throw 'WinGet is required; install Microsoft App Installer first.' }
            & $winget install --id $id --exact --source $source.SourceDetails.Name --accept-package-agreements --accept-source-agreements
            if ($LASTEXITCODE -ne 0) { throw "WinGet failed for ${id}: $LASTEXITCODE" }
        }
    }
}

$rtk = Find-Cli 'rtk'
if ($rtk) {
    & $rtk.Source gain --help *> $null
    if ($LASTEXITCODE -ne 0) { throw 'The existing rtk does not provide the expected gain command; resolve the name collision before installing.' }
    Write-Host 'rtk: existing compatible installation kept; hooks unchanged'
} elseif ($CheckOnly) {
    $missing += 'rtk'
    Write-Host 'rtk: missing'
} elseif ($PSCmdlet.ShouldProcess("RTK OSS $($rtkRelease.version)", 'Install checksum-verified Windows x64 CLI')) {
    if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'The pinned RTK release targets Windows x64.' }
    $installDir = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.local\bin'
    $target = Join-Path $installDir 'rtk.exe'
    if (Test-Path -LiteralPath $target) { throw "Existing file is outside PATH; inspect before replacing: $target" }
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
    $downloadDir = Join-Path $tempRoot ('profile-rtk-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $downloadDir | Out-Null
    try {
        $archive = Join-Path $downloadDir 'rtk.zip'
        Invoke-WebRequest -UseBasicParsing -Uri $rtkRelease.url -OutFile $archive
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $rtkRelease.sha256) { throw 'RTK archive checksum mismatch.' }
        Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $downloadDir 'files')
        $binary = @(Get-ChildItem -LiteralPath (Join-Path $downloadDir 'files') -Filter rtk.exe -Recurse -File)
        if ($binary.Count -ne 1) { throw 'Expected exactly one rtk.exe in the archive.' }
        & $binary[0].FullName --version
        if ($LASTEXITCODE -ne 0) { throw 'Downloaded RTK failed its version check.' }
        New-Item -ItemType Directory -Path $installDir -Force | Out-Null
        Copy-Item -LiteralPath $binary[0].FullName -Destination $target
        $userPath = [string][Environment]::GetEnvironmentVariable('Path', 'User')
        if (($userPath -split ';').TrimEnd('\') -notcontains $installDir.TrimEnd('\')) {
            [Environment]::SetEnvironmentVariable('Path', ($userPath.TrimEnd(';') + ';' + $installDir).TrimStart(';'), 'User')
        }
    } finally {
        $resolved = [IO.Path]::GetFullPath($downloadDir)
        if (-not $resolved.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase) -or [IO.Path]::GetFileName($resolved) -notlike 'profile-rtk-*') { throw 'Refusing cleanup outside the temporary RTK directory.' }
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}

if ($missing.Count) { exit 1 }
