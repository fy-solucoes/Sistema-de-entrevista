@echo off

title Desinstalar FY Entrevista

cd /d "%~dp0"

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0desinstalar.ps1"

echo.

pause

