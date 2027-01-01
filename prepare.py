"""Materialize a clean DeepTutor + StudyPilot tree. No credentials or existing install needed."""
import argparse
from hashlib import sha256
import json
import os
import runpy
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
BASE = "DeepTutor-1.7.7"
URL = "https://codeload.github.com/HKUDS/DeepTutor/zip/refs/tags/v1.7.7"
SHA256 = "3fa31882b3ffa37b8d367f56770685df6fad4477608986ece5e731f0f39f3fcb"
COMMIT = "1961fbe95a16f03c9e0b79834c4b9344454e42a0"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Use an existing, unmodified GitHub tag ZIP")
    args = parser.parse_args()
    target = ROOT / "runtime"
    if target.exists():
        raise SystemExit("runtime already exists. Keep your data and use a fresh checkout.")
    if not shutil.which("git"):
        raise SystemExit("Install Git first.")
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=ROOT) as scratch:
        temp = Path(scratch)
        archive = args.archive or temp / "upstream.zip"
        if not args.archive:
            print("Downloading HKUDS/DeepTutor v1.7.7 ...", flush=True)
            with urllib.request.urlopen(URL, timeout=90) as source, archive.open("xb") as out:
                shutil.copyfileobj(source, out)
        if sha256(archive.read_bytes()).hexdigest() != SHA256:
            raise SystemExit("Unexpected archive. Check the pinned tag and SHA-256 before use.")
        stage = temp / "runtime"
        (stage / "data/launcher01").mkdir(parents=True)
        with ZipFile(archive) as src:
            if src.comment.decode("ascii") != COMMIT:
                raise SystemExit("Unexpected source commit")
            src.extractall(stage)
        app = stage / BASE
        # 从临时源码根目录应用补丁，避免外层仓库让 git 跳过子目录。
        patches = sorted((ROOT / "patches").glob("*.patch"))
        if not patches:
            raise SystemExit("No StudyPilot patches found.")
        env = runpy.run_path(str(ROOT / "windows/launcher/study_environment.py"))["child_environment"](target)
        env["GIT_CEILING_DIRECTORIES"] = str(stage)
        subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn",
                        *map(str, patches)], cwd=app, check=True, env=env)
        manifest = json.loads((ROOT / "patches/files.json").read_text(encoding="utf8"))
        for name, expected in manifest.items():
            actual = (app / name).read_bytes().replace(b"\r\n", b"\n")
            if sha256(actual).hexdigest() != expected:
                raise SystemExit(f"Patch verification failed for {name}")
        shutil.copytree(ROOT / "src", app, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copytree(ROOT / "windows/launcher", app / ".vscode", dirs_exist_ok=True)
        for cmd in (ROOT / "windows").glob("*.cmd"):
            (stage / cmd.name).write_bytes(cmd.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        stage.rename(target)
        print(f"Verified {len(manifest)} changed files. Ready at {target}")


if __name__ == "__main__":
    main()
