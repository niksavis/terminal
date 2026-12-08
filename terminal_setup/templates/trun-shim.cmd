@echo off
where pwsh >nul 2>nul
if %errorlevel% neq 0 (
  echo trun needs pwsh 7. Install it with: winget install Microsoft.PowerShell 1>&2
  exit /b 2
)
pwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0trun.ps1" %*
exit /b %errorlevel%
