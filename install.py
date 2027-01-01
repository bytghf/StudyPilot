"""安装仓库内已经准备好的 Windows 实例，不修改系统 Python 或其他实例。"""
import os
import runpy
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
APP = ROOT / "runtime/DeepTutor-1.7.7"


def main():
    if os.name != "nt" or not (3, 11) <= sys.version_info[:2] < (3, 15):
        raise SystemExit("需要 Windows 和 Python 3.11 至 3.14，推荐 Python 3.13。")
    npm = shutil.which("npm.cmd")
    if not npm or not shutil.which("node.exe"):
        raise SystemExit("请先安装 Node.js 22 和 npm。")
    if not (APP / ".vscode/studypilot.py").is_file() or APP.resolve() != APP:
        raise SystemExit("请先运行 python prepare.py，runtime 不能重定向。")
    child_environment = runpy.run_path(str(ROOT / "windows/launcher/study_environment.py"))["child_environment"]
    clean = child_environment(APP.parent)
    # venv and ensurepip create their own child processes.
    os.environ.clear()
    os.environ.update(clean)
    py = APP / ".venv/Scripts/python.exe"
    if not py.exists():
        venv.create(APP / ".venv", with_pip=True)
    for args in (["--upgrade", "pip"], ["-r", "requirements/full.txt"], ["-e", ".", "--no-deps"]):
        subprocess.run([py, "-m", "pip", "install", *args], cwd=APP, check=True)
    subprocess.run([npm, "ci", "--legacy-peer-deps"], cwd=APP / "web", check=True)
    subprocess.run([py, "-I", "-B", "-X", "utf8", ".vscode/studypilot.py", "build-web"],
                   cwd=APP, check=True)
    print("安装完成。请双击 runtime 下的启动脚本。")


if __name__ == "__main__":
    main()
