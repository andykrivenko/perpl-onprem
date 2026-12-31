@echo off
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0bootstrap-fok.ps1" %*
