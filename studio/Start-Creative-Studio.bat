@echo off
if exist "%~dp0CreativeStudio.exe" (
  start "" "%~dp0CreativeStudio.exe"
  exit /b
)
start "" "%~dp0..\Chatterbox\runtime2\pythonw.exe" "%~dp0studio.py"
