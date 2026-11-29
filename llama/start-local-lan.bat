@echo off
REM Local AI for the LAN: llama.cpp llama-server on loopback + Headroom on 0.0.0.0:8787 with token.
REM Model: Qwen3.6-35B-A3B (MoE). llama.cpp auto-fit keeps what fits on the 8 GB GPU, expert weights in RAM:
REM measured 2026-10-25 on RTX 4060: prefill ~1050 tok/s, generation ~24 tok/s (7k-token prompt).
REM Run after every boot (double-click). Safe to re-run: running services are kept.
REM Docs: llama/README.md (model + flags), llama/LAN.md. Never bind llama-server or Ollama to 0.0.0.0 (no auth).
setlocal EnableDelayedExpansion
set "EXITCODE=1"
title Local AI (LAN)

set "LLAMA_EXE=D:\llm\llama.cpp\llama-server.exe"
set "MODEL_FILE=D:\llm_models\gguf\Qwen3.6-35B-A3B-UD-IQ4_XS.gguf"
set "MODEL_ALIAS=qwen3.6-35b-a3b"
set "LLAMA_PORT=8090"
REM Clients must use the same context limit as CTX. FIT_TARGET: VRAM (MiB) auto-fit leaves free for other apps;
REM 512 is ~4% faster but browsers/desktop can then push llama-server into shared memory (10x slower).
REM Never force -ngl/--n-cpu-moe: that disables auto-fit and overflowed VRAM (prefill 100 tok/s).
set "CTX=131072"
set "FIT_TARGET=1024"
set "THREADS=6"
REM PARALLEL = llama-server slots (-np) and Headroom admission-queue slots; keep them equal.
set "PARALLEL=1"
if not defined HEADROOM_PYTHON set "HEADROOM_PYTHON=%APPDATA%\uv\tools\headroom-ai\Scripts\python.exe"
set "LOGDIR=%LOCALAPPDATA%\local-ai"
set "TIMEOUT_EXE=%SystemRoot%\System32\timeout.exe"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

if not exist "%LLAMA_EXE%" (echo [FAIL] llama-server not found: %LLAMA_EXE% ^(README "Install"^) & goto :end)
if not exist "%MODEL_FILE%" (echo [FAIL] Model not found: %MODEL_FILE% ^(README "Model"^) & goto :end)
if not exist "%HEADROOM_PYTHON%" (echo [FAIL] Headroom Python not found: %HEADROOM_PYTHON% & goto :end)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0headroom-service.ps1" -Action Validate
if errorlevel 1 (echo [FAIL] Set HEADROOM_PROXY_TOKEN as described in LAN.md & goto :end)

REM ---- 1. Free the GPU: an Ollama model in VRAM would starve llama-server ----
tasklist /FI "IMAGENAME eq ollama.exe" 2>nul | findstr /i "ollama.exe" >nul
if !errorlevel! equ 0 (
    echo [..] Stopping Ollama to free VRAM ^(fallback only; start it by hand if needed^)
    taskkill /IM ollama.exe /F >nul 2>&1
    taskkill /IM "ollama app.exe" /F >nul 2>&1
)

REM ---- 2. llama-server (127.0.0.1 only) ----
curl.exe -s -m 2 -o nul -w "%%{http_code}" http://127.0.0.1:%LLAMA_PORT%/health 2>nul | findstr "200" >nul
if !errorlevel! equ 0 (
    echo [ok] llama-server already running
) else (
    echo [..] Starting llama-server on 127.0.0.1:%LLAMA_PORT% ^(%MODEL_ALIAS%, ctx %CTX%, auto-fit margin %FIT_TARGET% MiB^)
    REM LLAMA_API_KEY (env, never argv) = proxy token: Docker containers and local processes reach loopback ports too.
    REM headroom_host.py adds the same key to its upstream calls.
    powershell -NoProfile -Command "$t = $env:HEADROOM_PROXY_TOKEN; if (-not $t) { $t = [Environment]::GetEnvironmentVariable('HEADROOM_PROXY_TOKEN','User') }; $env:LLAMA_API_KEY = $t; Start-Process -FilePath '%LLAMA_EXE%' -ArgumentList '-m %MODEL_FILE% --alias %MODEL_ALIAS% --host 127.0.0.1 --port %LLAMA_PORT% -fitt %FIT_TARGET% -b 2048 -ub 2048 --load-mode none -fa on -ctk q8_0 -ctv q8_0 -c %CTX% -np %PARALLEL% -t %THREADS% --jinja --temp 0.6 --top-p 0.95 --top-k 20 --min-p 0 --presence-penalty 0 --no-ui' -WindowStyle Hidden -RedirectStandardOutput '%LOGDIR%\llama-server.out.log' -RedirectStandardError '%LOGDIR%\llama-server.log'"
    REM /health answers 503 while the model loads (~30 s warm, several minutes after a reboot), 200 when ready.
    call :wait200 "http://127.0.0.1:%LLAMA_PORT%/health" 600 || (echo [FAIL] llama-server not ready - see %LOGDIR%\llama-server.log & goto :end)
    echo [ok] llama-server up
)
netstat -an | findstr /r /c:"0\.0\.0\.0:%LLAMA_PORT% " >nul
if !errorlevel! equ 0 echo [WARN] llama-server listens on all interfaces - restart it on 127.0.0.1
REM /props requires the API key; 200 here means an old llama-server started without LLAMA_API_KEY.
curl.exe -s -m 2 -o nul -w "%%{http_code}" http://127.0.0.1:%LLAMA_PORT%/props 2>nul | findstr "401" >nul
if !errorlevel! neq 0 echo [WARN] llama-server accepts requests without a key - run stop-local-lan.bat, then this script

REM ---- 3. Strict Headroom (all peers, token stays in environment) ----
set "HEADROOM_OFFLINE=1"
set "DO_NOT_TRACK=1"
set "OPENAI_TARGET_API_URL=http://127.0.0.1:%LLAMA_PORT%/v1"
set "HEADROOM_QUEUE_SLOTS=%PARALLEL%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0headroom-service.ps1" -Action Start
if errorlevel 1 (echo [FAIL] Strict Headroom did not pass token checks & goto :end)

REM ---- 4. LAN access ----
REM HTTPS on 8443 when HEADROOM_TLS_CERT is set (process or User env), else plain HTTP on 8787.
for /f "usebackq tokens=1,2" %%a in (`powershell -NoProfile -Command "if ($env:HEADROOM_TLS_CERT -or [Environment]::GetEnvironmentVariable('HEADROOM_TLS_CERT','User')) { 'https 8443' } else { 'http 8787' }"`) do (set "LANSCHEME=%%a" & set "LANPORT=%%b")
REM exit 0 = enabled, Private profile only, explicit IPs, LAN port; 2 = too broad (other profile, LocalSubnet/Any keyword); 3 = wrong port; 1 = missing
powershell -NoProfile -Command "$r = @(Get-NetFirewallRule -DisplayName 'Headroom 8787 LAN' -ErrorAction SilentlyContinue | Where-Object Enabled -eq 'True'); if (-not $r.Count) { exit 1 }; $a = @($r | Get-NetFirewallAddressFilter | ForEach-Object { $_.RemoteAddress }); $wide = @($a | Where-Object { $_ -notmatch '\A[0-9A-Fa-f:./-]+\z' }); $prof = @($r | Where-Object { [string]$_.Profile -ne 'Private' }); if ($prof.Count -or $wide.Count -or -not $a.Count) { exit 2 }; $ports = @($r | Get-NetFirewallPortFilter | ForEach-Object { [string]$_.LocalPort }); if ($ports -notcontains '%LANPORT%') { exit 3 }; exit 0"
set "FWSTATE=!errorlevel!"
if "!FWSTATE!"=="0" (echo [ok] Firewall rule 'Headroom 8787 LAN' enabled: Private profile, listed device IPs only, port !LANPORT!) else if "!FWSTATE!"=="2" (echo [WARN] Firewall rule 'Headroom 8787 LAN' too broad - needs -Profile Private and explicit -RemoteAddress device IPs, see LAN.md step 4) else if "!FWSTATE!"=="3" (echo [WARN] Firewall rule 'Headroom 8787 LAN' does not open port !LANPORT! - see LAN.md step 4) else (echo [WARN] Firewall rule missing - run LAN.md step 4 in an admin PowerShell)
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "(Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } | Select-Object -First 1).IPv4Address.IPAddress"`) do set "LANIP=%%i"
echo [ok] LAN endpoint: !LANSCHEME!://!LANIP!:!LANPORT!/v1  model %MODEL_ALIAS%  (auth: Bearer + value of HEADROOM_PROXY_TOKEN)
if "!LANSCHEME!"=="http" echo [WARN] Plain HTTP: token and prompts cross the LAN in cleartext - trusted private network only, otherwise enable TLS ^(LAN.md "Transport security"^)

set "EXITCODE=0"

:end
echo.
if "%EXITCODE%"=="0" (echo Done. llama-server and authenticated Headroom run hidden in the background ^(logs: %LOGDIR%^) ) else (echo [FAIL] Local stack startup did not complete.)
echo Stop them: stop-local-lan.bat. This window closes in 10 s.
"%TIMEOUT_EXE%" /t 10 >nul 2>&1
exit /b %EXITCODE%

:wait
REM :wait <url> <seconds>  -> errorlevel 0 when the URL answers at all
for /l %%s in (1,1,%~2) do (
    curl.exe -s -m 2 %~1 >nul 2>&1 && exit /b 0
    REM ping as a 1 s delay: timeout.exe exits at once when there is no console (scheduled task, redirected stdin)
    ping -n 2 127.0.0.1 >nul
)
exit /b 1

:wait200
REM :wait200 <url> <seconds>  -> errorlevel 0 when the URL returns HTTP 200
for /l %%s in (1,1,%~2) do (
    for /f %%c in ('curl.exe -s -m 2 -o nul -w "%%{http_code}" %~1 2^>nul') do if "%%c"=="200" exit /b 0
    REM ping as a 1 s delay: timeout.exe exits at once when there is no console (scheduled task, redirected stdin)
    ping -n 2 127.0.0.1 >nul
)
exit /b 1
