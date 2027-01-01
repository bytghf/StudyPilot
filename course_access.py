"""本机 DeepSeek 课件授权。仅登记用户指定的知识库、文件名称和版本。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

TARGET = Path(__file__).resolve().parent / "runtime/data/launcher01/deepseek-courses.json"


def edit(target, action, kb, name, source=None):
    if target.resolve() != target or not target.parent.is_dir():
        raise SystemExit("请先运行 prepare.py，授权文件所在目录不能重定向。")
    if not kb.strip() or not name or "\\" in name or ":" in name or any(
            part in ("", ".", "..") for part in name.split("/")):
        raise SystemExit("请提供知识库名称和库内相对路径。")
    rows = json.loads(target.read_text("utf8")) if target.exists() else []
    if not isinstance(rows, list) or any(not isinstance(item, list) or len(item) != 3 for item in rows):
        raise SystemExit("本机授权文件格式异常。")
    rows = [item for item in rows if item[:2] != [kb, name]]
    if action == "allow":
        if not source or not source.is_file() or source.suffix.lower() not in {".pdf", ".pptx"}:
            raise SystemExit("请选择本机 PDF 或 PPTX 文件。")
        if source.name != Path(name).name:
            raise SystemExit("库内文件名与本机文件名不符。")
        with source.open("rb") as stream:
            rows.append([kb, name, hashlib.file_digest(stream, "sha256").hexdigest()])
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, mode="w", encoding="utf8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    os.replace(f.name, target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["allow", "revoke"])
    parser.add_argument("library", help="知识库显示名称")
    parser.add_argument("file", type=Path, help="授权时提供原件路径，撤销时只需文件名")
    parser.add_argument("--relative-name", help="知识库内相对路径，使用正斜杠")
    parser.add_argument("--confirm-excerpts", action="store_true", help="同意向 DeepSeek 提交该版本的目录和相关文字片段")
    args = parser.parse_args()
    if args.action == "allow" and not args.confirm_excerpts:
        parser.error("仅对有权提交的资料使用 --confirm-excerpts 确认。")
    edit(TARGET, args.action, args.library, args.relative_name or args.file.name, args.file)
    print("本机 DeepSeek 课件授权已更新。")
