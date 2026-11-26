@echo off
REM Stops the local AI stack started by start-local-lan.bat (Headroom, then llama-server; Ollama too if it runs).
title Stop local AI
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0headroom-service.ps1" -Action Stop
if errorlevel 1 exit /b 1
taskkill /IM llama-server.exe /F >nul 2>&1 && (echo [ok] llama-server stopped) || (echo [--] llama-server was not running)
taskkill /IM ollama.exe /F >nul 2>&1 && (echo [ok] Ollama stopped) || (echo [--] Ollama was not running)
"%SystemRoot%\System32\timeout.exe" /t 5 >nul 2>&1
exit /b 0
