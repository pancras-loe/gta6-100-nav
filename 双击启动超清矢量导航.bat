@echo off
title GTA 6 100% HD Street-Nav Server (http://127.0.0.1:8765/)
cd /d "%~dp0"
where node >nul 2>nul
if not errorlevel 1 (
  node server.js %*
  goto :end
)
if exist "D:\Dev\node\node.exe" (
  "D:\Dev\node\node.exe" server.js %*
  goto :end
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0server.ps1" %*
:end
pause
