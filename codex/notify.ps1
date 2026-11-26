# Codex passes one JSON argument. Never print or persist its message contents.
param([string]$Payload)
$ErrorActionPreference = 'Stop'
try {
    $event = $Payload | ConvertFrom-Json
    if ($event.type -ne 'agent-turn-complete') { exit 0 }
    1..2 | ForEach-Object {
        [System.Media.SystemSounds]::Exclamation.Play()
        Start-Sleep -Milliseconds 500
    }
} catch {
    # Notification failures must not interrupt coding.
    exit 0
}
