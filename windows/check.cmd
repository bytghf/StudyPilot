@echo off
setlocal
chcp 65001 >nul
set "ROOT=%~dp0DeepTutor-1.7.7"
"%ROOT%\.venv\Scripts\python.exe" -I -B -X utf8 "%ROOT%\.vscode\studypilot.py" check
pause
