@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-AOSP17.ps1" %*
pause
