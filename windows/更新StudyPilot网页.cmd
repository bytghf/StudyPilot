@echo off
setlocal
chcp 65001 >nul
set "ROOT=%~dp0DeepTutor-1.7.7"
if not exist "%ROOT%\.venv\Scripts\python.exe" (
  echo 未找到 StudyPilot 项目虚拟环境，请检查解压目录及 Python 依赖。
  pause
  exit /b 1
)
"%ROOT%\.venv\Scripts\python.exe" -I -B -X utf8 "%ROOT%\.vscode\studypilot.py" build-web
if errorlevel 1 (
  pause
  exit /b 1
)
echo 请双击启动StudyPilot.cmd 打开新版。
pause
exit /b 0
