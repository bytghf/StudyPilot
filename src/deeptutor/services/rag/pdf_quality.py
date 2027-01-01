"""按原件版本检查和校正 PDF 文字。校正仅供库内本地搜索，绝不替换引用原文。"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from uuid import uuid4

from deeptutor.knowledge.indexing_run import acquire_index_lease
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.rag.source_pages import source_digest
from deeptutor.services.rag.source_visuals import source_file


MAX_FILTER_PAGES = 10_000


class PdfConflict(ValueError):
    """资料或校正版本不再匹配。"""


def _store(root: Path, path: str, digest: str) -> Path:
    key = hashlib.sha256(f"{path}\0{digest}".encode()).hexdigest()
    target = root / ".pdf-corrections" / (key + ".json")
    if target.resolve() != root.resolve() / ".pdf-corrections" / target.name:
        raise ValueError("校正目录无效。")
    return target


def _load(target: Path) -> dict:
    if not target.exists():
        return {}
    data = json.loads(target.read_bytes())
    if not isinstance(data, dict) or not all(
        k.isdecimal() and isinstance(v, dict) and isinstance(v.get("revision"), str)
        and (v.get("text") is None or isinstance(v["text"], str))
        for k, v in data.items()
    ):
        raise ValueError("校正记录异常。")
    return data


@contextmanager
def _open(root: Path, key: str, expected: str | None = None):
    import pymupdf

    if (not key.lower().endswith(".pdf") or re.search(r"[\x00-\x1f\\:]", key)
            or any(not p.strip() or p in (".", "..") for p in key.split("/"))):
        raise ValueError("无效的 PDF 路径。")
    file = source_file(root, key)
    if file.resolve() != root.resolve() / "raw" / key or file.stat().st_size > 512 * 1024**2:
        raise ValueError("无法核对 PDF 文件。")
    digest = source_digest(file)
    if expected is not None and digest != expected:
        raise PdfConflict("资料已换版，请重新自检。")
    with pymupdf.open(file) as pdf:
        if not pdf.is_pdf or pdf.needs_pass or not len(pdf):
            raise ValueError("请使用可读的未加密 PDF。")
        yield pdf, file, digest, _store(root, key, digest)
    if source_digest(file) != digest:
        raise PdfConflict("处理时资料已更新，请重新自检。")


def _page(pdf, number, edits):
    if not 1 <= number <= len(pdf):
        raise ValueError("页码超出范围。")
    edit = edits.get(str(number), {})
    corrected = edit.get("text") is not None
    text = edit["text"] if corrected else pdf[number - 1].get_text(sort=True)
    return {"page": number, "revision": edit.get("revision", "0"),
            "corrected": corrected, "text": text}


def _status(text: str, corrected: bool) -> str:
    if corrected:
        return "corrected"
    if not text.strip():
        return "no_text"
    if "\ufffd" in text or any(unicodedata.category(c) == "Co" for c in text):
        return "suspect"
    return "text"


def _index(file, key, catalog, count):
    if catalog is None:
        return "unavailable", {}
    from deeptutor.services.rag.pipelines.llamaindex.exercise_lookup import _scoped_pages

    try:
        rows = _scoped_pages(file, key, json.loads(catalog.read_bytes()))
        if len(rows) == count and all(
            row.get("page_status") in ("searchable", "needs_ocr") for row in rows.values()
        ):
            return "ready", rows
    except (ValueError, OSError, TypeError, AttributeError, KeyError):
        pass
    return "mismatch", {}


def inspect_pdf(root: Path, key: str, catalog: Path | None):
    with _open(root, key) as (pdf, file, digest, target):
        edits = _load(target)
        state, rows = _index(file, key, catalog, len(pdf))
        pages = []
        for i in range(1, len(pdf) + 1):
            item = _page(pdf, i, edits)
            pages.append({
                "page": i, "revision": item["revision"], "chars": len(item["text"].strip()),
                "status": _status(item["text"], item["corrected"]),
                "indexed": rows[i]["page_status"] == "searchable" if rows else None,
            })
        return {"source_path": key, "source_hash": digest, "page_count": len(pdf),
                "index_status": state, "pages": pages}


def read_page(root, key, digest, number):
    with _open(root, key, digest) as (pdf, _, _, target):
        return _page(pdf, number, _load(target))


def correct_page(root, key, digest, number, revision, text):
    if text is not None and (not text.strip() or len(text) > 20_000 or "\0" in text):
        raise ValueError("校正文应包含 1 至 20000 个字符。")
    # 和上传、删除互斥。校验旧版本后才原子替换，撤回同样推进版本号。
    with acquire_index_lease(root):
        with _open(root, key, digest) as (pdf, _, _, target):
            edits = _load(target)
            if edits.get(str(number), {}).get("revision", "0") != revision:
                raise PdfConflict("本页已被修改，请重新载入再编辑。")
            edits[str(number)] = {"revision": uuid4().hex, "text": text}
            updated = _page(pdf, number, edits)
        atomic_write_json(target, edits)
        return updated


def _normalize(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def search_pdf(root, key, digest, query, pages: list[int] | None = None):
    """先在给定版本的指定页查找，再截取前 50 条。空列表表示大纲内无页。"""
    needle = _normalize(query)
    if not needle:
        raise ValueError("请输入关键词。")
    matches = []
    total = 0
    with _open(root, key, digest) as (pdf, _, _, target):
        if pages is None:
            selected = range(1, len(pdf) + 1)
        else:
            if (not isinstance(pages, list) or len(pages) > MAX_FILTER_PAGES
                    or any(type(i) is not int or not 1 <= i <= len(pdf) for i in pages)):
                raise ValueError("筛选页码必须是本文件范围内的整数。")
            selected = sorted(set(pages))
        edits = _load(target) if selected else {}
        for i in selected:
            item = _page(pdf, i, edits)
            plain = " ".join(item["text"].split())
            normalized = _normalize(plain)
            at = normalized.find(needle)
            if at < 0:
                continue
            total += 1
            if len(matches) < 50:
                # 全角、连字及单位符号展开后长度可能变化，不能拿匹配偏移切原文。
                raw_at = plain.find(" ".join(query.split()))
                if raw_at >= 0:
                    excerpt = plain[max(0, raw_at - 40):raw_at + len(query) + 60]
                else:
                    excerpt = normalized[max(0, at - 40):at + len(needle) + 60]
                matches.append({"page": i, "snippet": excerpt, "corrected": item["corrected"]})
    result = {"matches": matches, "total": total}
    if pages is not None:
        # 保留请求顺序与重复项，前端可核对服务端确实应用了本次范围。
        result["applied_pages"] = pages
    return result
