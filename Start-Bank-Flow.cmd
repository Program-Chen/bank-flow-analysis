@echo off
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\start_local_trial.ps1"
if errorlevel 1 pause
