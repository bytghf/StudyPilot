"""StudyPilot 本地学习资料快照。只恢复到新目录，不写回运行库。"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[2]
APP = "DeepTutor-1.7.7"
DATABASES = {
    "user/chat_history.db": "sessions",
    "user/chat_history.db.papers.sqlite3": "papers",
    "user/workspace/learning/mastery/mastery.sqlite3": "mastery_paths",
    "user/workspace/reading/_catalog.sqlite3": "reading_materials",
    "user/workspace/library/library.db": "library_files",
}
DOCS = {".pdf", ".pptx", ".ppt", ".docx", ".doc", ".epub", ".jpg", ".jpeg", ".webp", ".png"}
MEDIA = DOCS | {".txt", ".md", ".mp3", ".mp4", ".wav", ".m4a", ".webm",
                ".mov", ".mkv", ".m4v", ".aac", ".ogg", ".flac", ".gif", ".bmp",
                ".xlsx", ".xls", ".csv", ".tiff", ".tif"}
NOTES = {"manifest.json", "outline.json", "annotations.json", "position.json",
         "unit_refs.json", "media.json", "_epub_pairings.json"}
ZIP = "course-materials.zip"
FORMAT = "studypilot-local-1"


def require(ok, message="备份结构异常，请保留原件并重新备份。"):
    if not ok:
        raise ValueError(message)


def digest(path: Path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def plain(path: Path):
    """拒绝链接、目录联接、重定向文件和硬链接。"""
    info = path.lstat()
    require(not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
            "发现链接或特殊文件，请先将原件保存在本机普通目录。")
    return info


def checked(path: Path):
    path = path.absolute()
    require(".." not in path.parts and not path.anchor.startswith("\\\\"))
    for item in [*reversed(path.parents), path]:
        if os.path.lexists(item):
            plain(item)
    require(path.resolve() == path)
    return path


def safe_name(name):
    return (isinstance(name, str) and name and not name.startswith(".")
            and not name.lower().endswith((".dpapi", ".pem", ".pfx", ".key", ".token", ".secret"))
            and name.lower() not in ("auth.json", "model_catalog.json")
            and name == name.rstrip(" .") and not re.search(r'[\\/:*?"<>|\x00-\x1f]', name)
            and not re.match(r"(?i)^(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)", name)
            and not re.search(r"(?i)^(?:\.?env|credentials?|secrets?|api[_-]?key|tokens?|passwords?)(?:[._-]|$)", name))


def kind(name: str):
    """创建与恢复共用同一份相对路径白名单。"""
    if name == ZIP:
        return "archive"
    p = name.split("/")
    if not all(safe_name(x) or x in (".deeptutor", ".pdf-corrections") for x in p):
        return None
    ext = Path(p[-1]).suffix.lower()
    if ".pdf-corrections" in p and (len(p) < 4 or p[-4] != "knowledge_bases" or p[-2] != ".pdf-corrections"):
        return None
    if p[0] == "data" and len(p) >= 3 and p[1] in ("course-os", "course-math"):
        if p[2].startswith("04-") or ".deeptutor" in p:
            return None
        return "course" if ext in DOCS else None
    if (len(p) == 4 and p[:2] == ["data", "学习记忆"]
            and re.fullmatch(r"[\w-]+_ws_[a-f0-9]{32}", p[2])
            and p[3] in {"README.md", "知识点.md", "问题.md", "错题.md", "记录.md", "分析笔记.md", "memory.json",
                         "长期记忆.md", "记忆进度.json"}):
        return "note"
    if p[:2] != [APP, "data"]:
        return None
    p = p[2:]
    if p[:2] == ["user", "workspaces"] and len(p) > 3:
        if not re.fullmatch(r"ws_[a-zA-Z0-9_-]+", p[2]):
            return None
        if p[3:5] == ["chat", "attachments"] and ".deeptutor" not in p:
            return "attachment" if ext in MEDIA else None
        if p[3:5] != [".deeptutor", "data"]:
            return None
        p = p[5:]
    if ".deeptutor" in p:
        return None
    if "/".join(p) in DATABASES:
        return "database"
    if p == ["learning_journal", "journal.json"]:
        return "note"
    if (len(p) == 4 and p[0] == "knowledge_bases" and p[2] == ".pdf-corrections"
            and re.fullmatch(r"[0-9a-f]{64}\.json", p[-1])):
        return "correction"
    if ".pdf-corrections" in p:
        return None
    if len(p) >= 4 and p[0] == "knowledge_bases" and p[2] == "raw":
        return "original" if ext in MEDIA else None
    if p[:2] != ["user", "workspace"] or len(p) < 4:
        return None
    if p[2] in ("book", "book_learning") and p[3].startswith("book_"):
        if len(p) == 5 and p[-1] in {"manifest.json", "spine.json", "progress.json", "inputs.json",
                                    "learning_captures.json", "page_chat_sessions.json"}:
            return "note"
        if len(p) == 6 and p[4] == "pages" and ext == ".json":
            return "note"
        if len(p) >= 6 and p[4] == "assets" and ext in MEDIA:
            return "original"
    if p[2] in ("method_cards", "corrections") and ext == ".json":
        return "note"
    if p[2:4] == ["chat", "attachments"] and ext in MEDIA:
        return "attachment"
    if p[2] == "notebook" and len(p) == 4 and re.fullmatch(r"(?:notebooks_index|[a-f0-9-]{8,36})\.json", p[-1]):
        return "note"
    if p[2] in ("library", "notebook", "learning_journal", "method_cards", "corrections", "papers"):
        return "note" if ext in MEDIA else None
    if p[2] != "reading":
        return None
    if len(p) >= 7 and p[4] == "revisions" and re.fullmatch(r"\d{6,}", p[5]):
        p = p[:4] + p[6:]
    if len(p) in (4, 5) and p[-1] in NOTES:
        return "annotation"
    if len(p) >= 6:
        if p[4] in ("raw", "assets", "media") and ext in MEDIA:
            return "original"
        if p[4] == "units" and ext == ".txt":
            return "text"
        if p[4] in ("annotations", "positions", "bookmarks") and ext == ".json":
            return "annotation"
    return None


def listing(root: Path):
    data = root / APP / "data"
    dirs = [data]
    found = {}
    def add(file):
        name = file.relative_to(root).as_posix()
        category = kind(name)
        if category:
            info = plain(file)
            require(stat.S_ISREG(info.st_mode))
            wal_state = None
            if category == "database":
                wal = file.with_name(file.name + "-wal")
                if os.path.lexists(wal):
                    extra = plain(wal)
                    if extra.st_size:
                        wal_state = (extra.st_size, extra.st_mtime_ns)
            found[name] = (category, info.st_size, info.st_mtime_ns, wal_state)
    def visit(folder):
        if not checked(folder).exists():
            return
        for file in sorted(folder.iterdir()):
            if safe_name(file.name):
                if stat.S_ISDIR(plain(file).st_mode):
                    visit(file)
                else:
                    add(file)
    spaces = checked(data / "user/workspaces")
    if spaces.exists():
        for folder in spaces.iterdir():
            if re.fullmatch(r"ws_[a-zA-Z0-9_-]+", folder.name):
                dirs.append(checked(folder / ".deeptutor/data"))
                visit(folder / "chat/attachments")
    for folder in dirs:
        for rel in DATABASES:
            path = checked(folder / rel)
            if path.exists():
                add(path)
        visit(folder / "user/workspace/chat/attachments")
        journal = checked(folder / "learning_journal/journal.json")
        if journal.exists():
            add(journal)
        for feature in ("reading", "book", "book_learning", "library", "notebook", "learning_journal",
                        "method_cards", "corrections", "papers"):
            visit(folder / "user/workspace" / feature)
        kb = checked(folder / "knowledge_bases")
        if kb.exists():
            for space in kb.iterdir():
                if safe_name(space.name) and space.is_dir():
                    visit(space / "raw")
                    visit(space / ".pdf-corrections")
    visit(root / "data" / "学习记忆")
    for course in ("course-os", "course-math"):
        folder = checked(root / "data" / course)
        if folder.exists():
            for path in folder.iterdir():
                if safe_name(path.name) and not path.name.startswith("04-"):
                    if stat.S_ISDIR(plain(path).st_mode):
                        visit(path)
                    else:
                        add(path)
    if checked(root / ZIP).exists():
        with zipfile.ZipFile(root / ZIP) as z:
            require(all(Path(f.filename).suffix.lower() in DOCS and not (f.flag_bits & 1)
                        for f in z.infolist() if not f.is_dir()), "课程资料包中含未知文件，未写入。")
        add(root / ZIP)
    require(f"{APP}/data/user/chat_history.db" in found, "没有找到正式学习库，未生成空备份。")
    return found


def connect(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=4)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def check_db(path, name):
    with closing(connect(path)) as db:
        table = next(t for suffix, t in DATABASES.items() if name.endswith("/" + suffix))
        require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone(),
                "数据库缺少必要的学习表。")
        require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "学习库未通过完整性检查。")


def copy_db(src, out):
    deadline = time.monotonic() + 90
    def progress(status, remaining, total):
        if time.monotonic() > deadline:
            raise TimeoutError("学习库正忙，请稍后重试。")
    for suffix in ("-wal", "-shm", "-journal"):
        checked(src.with_name(src.name + suffix))
    with closing(connect(src)) as db, closing(sqlite3.connect(out)) as target:
        db.backup(target, pages=512, progress=progress, sleep=.1)
        target.execute("PRAGMA journal_mode=DELETE").fetchone()


def unique(prefix):
    return prefix + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]


def verify(folder: Path):
    folder = checked(folder)
    manifest = checked(folder / "manifest.json")
    seal = checked(folder / "manifest.sha256")
    require(manifest.stat().st_size < 64 * 1024**2 and seal.stat().st_size == 64)
    require(digest(manifest) == seal.read_text("ascii"), "清单校验失败，未执行恢复。")
    meta = json.loads(manifest.read_bytes())
    require(isinstance(meta, dict) and meta.get("format") == FORMAT)
    files = meta.get("files")
    require(isinstance(files, list) and files)
    seen = set()
    for n, rec in enumerate(files):
        require(isinstance(rec, dict))
        name = rec.get("path")
        require(isinstance(name, str) and name.casefold() not in seen)
        seen.add(name.casefold())
        category = kind(name)
        require(category and category == rec.get("kind"))
        blob = folder / f"{n:08d}.bin"
        info = plain(blob)
        require(info.st_size == rec.get("bytes") and digest(blob) == rec.get("sha256"),
                "文件内容校验失败，未执行恢复。")
        if category == "database":
            check_db(blob, name)
    require(f"{APP}/data/user/chat_history.db".casefold() in seen)
    return files


def space_names(root):
    """仅保存本项目所管理工作区的名称，避免恢复后重新绑定原机绝对路径。"""
    data = root / APP / "data/user"
    index = checked(data / ".runtime/workspaces.sqlite3")
    result = {}
    if index.exists():
        with closing(connect(index)) as db:
            for wid, payload in db.execute("SELECT id,payload FROM workspaces ORDER BY id"):
                if not re.fullmatch(r"ws_[a-zA-Z0-9_-]+", wid):
                    continue
                obj = json.loads(payload)
                if Path(obj["path"]) == data / "workspaces" / wid:
                    result[wid] = {"name": obj.get("display_name", ""),
                                   "archived": bool(obj.get("archived")),
                                     **{k: obj[k] for k in ("study_group", "study_origin", "study_order") if k in obj}}
    return result


def create(root: Path, destination: Path):
    root = checked(root)
    destination = checked(destination)
    require(not destination.exists(), "备份目录已存在，请使用新目录。")
    inputs = listing(root)
    spaces = space_names(root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".sp-save-") as scratch:
        stage = Path(scratch) / "snapshot"
        stage.mkdir()
        files = []
        for i, (name, (category, _, _, _)) in enumerate(sorted(inputs.items())):
            src, out = root / name, stage / f"{i:08d}.bin"
            if category == "database":
                copy_db(src, out)
            else:
                shutil.copyfile(src, out)
            checksum = digest(out)
            if category != "database":
                require(checksum == digest(src), "原件在复制过程中变化，未完成备份。")
            files.append(dict(path=name, kind=category, bytes=out.stat().st_size, sha256=checksum))
        manifest = stage / "manifest.json"
        manifest.write_text(json.dumps(dict(format=FORMAT, files=files, workspaces=spaces), ensure_ascii=False, indent=2),
                            encoding="utf8")
        (stage / "manifest.sha256").write_text(digest(manifest), encoding="ascii")
        verify(stage)
        require(inputs == listing(root) and spaces == space_names(root), "备份期间学习库发生变化，请等写入结束后重试。")
        # 同卷重命名。未完成或校验失败的目录不会出现在可选备份中。
        require(not os.path.lexists(destination))
        stage.rename(destination)
    return files


def restore(folder: Path, destination: Path):
    """只向新的独立目录还原，运行中的目录不会作为目标。"""
    destination = checked(destination)
    folder = checked(folder)
    require(not destination.is_relative_to(folder) and not os.path.lexists(destination),
            "只允许恢复到不存在的独立目录，未覆盖任何文件。")
    files = verify(folder)
    # 对照表只供人工辨识，不注册目录，也不改变活动工作区。
    meta_path = folder / "manifest.json"
    raw = meta_path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == (folder / "manifest.sha256").read_text("ascii"))
    labels = json.loads(raw).get("workspaces", {})
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".sp-read-") as scratch:
        stage = Path(scratch) / "restored"
        stage.mkdir()
        if labels:
            (stage / "工作区对照.json").write_text(
                json.dumps(labels, ensure_ascii=False, indent=2), encoding="utf8")
        for n, rec in enumerate(files):
            name = rec["path"]
            target = stage / name
            require(target.resolve().is_relative_to(stage))
            target.parent.mkdir(parents=True, exist_ok=True)
            src = folder / f"{n:08d}.bin"
            plain(src)
            with src.open("rb") as src_file, target.open("xb") as dest_file:
                shutil.copyfileobj(src_file, dest_file, 1024 * 1024)
            require(digest(target) == rec["sha256"], "恢复副本与备份不一致。")
            if rec["kind"] == "database":
                check_db(target, name)
        require(not os.path.lexists(destination))
        stage.rename(destination)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "verify", "restore"])
    parser.add_argument("--name", help="指定本机备份目录名，默认选择最新一次备份")
    args = parser.parse_args()
    base = checked(ROOT / "data" / "backups")
    if args.action == "create":
        dest = base / unique("snapshot-")
        files = create(ROOT, dest)
        print("已建立本机备份并通过完整性检查。请妥善保管，内容未加密。")
        print(dest)
    else:
        pattern = r"snapshot-\d{8}-\d{6}-[a-f0-9]{8}"
        folders = sorted(p for p in base.glob("snapshot-*") if re.fullmatch(pattern, p.name))
        require(folders, "没有找到本机备份。")
        if args.name:
            require(re.fullmatch(pattern, args.name), "备份名称有误。")
        source = (base / args.name) if args.name else folders[-1]
        print("选用本机备份", source.name)
        if args.action == "restore":
            dest = ROOT / "data" / "restored" / unique("copy-")
            files = restore(source, dest)
            print("已恢复到下方独立目录。原有学习库保持不变。")
            print(dest)
        else:
            files = verify(source)
            print("清单、文件和数据库校验通过。")
    print("共", len(files), "项，其中学习数据库", sum(f["kind"] == "database" for f in files), "个。")
    print("范围限于项目内的指定学习资料与记录，外部工作区、模型设置和密钥不在备份内。")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, zipfile.BadZipFile) as exc:
        print(str(exc) if isinstance(exc, ValueError) else
              f"操作未完成（{type(exc).__name__}）。请核对目录、文件占用和磁盘空间。")
        raise SystemExit(1)
