@echo off
setlocal
chcp 65001 >nul
set "ROOT=%~dp0DeepTutor-1.7.7"
set "PY=%ROOT%\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo 未找到项目的 Python 环境，请先修复本机安装。
  pause
  exit /b 1
)
"%PY%" -I -B -X utf8 "%ROOT%\.vscode\studypilot_backup.py" restore
set "RC=%errorlevel%"
if not "%STUDYPILOT_NO_PAUSE%"=="1" pause
exit /b %RC%
