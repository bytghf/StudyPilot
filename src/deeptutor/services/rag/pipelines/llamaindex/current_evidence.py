"""按当前原件校验命中片段。所有校验在工作线程中完成，不跨请求缓存摘要。"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

from deeptutor.services.rag.source_pages import source_digest


def bind_source_versions(documents: list[Any], raw_root: Path) -> None:
    """为此前只有 file_path 的正文和图像附加原件身份，不向模型传递路径或摘要。"""
    raw = raw_root.resolve()
    digests = {}
    for doc in documents:
        meta = doc.metadata
        if meta.get("source_digest") or not meta.get("file_path"):
            continue
        path = Path(meta["file_path"]).resolve()
        if not path.is_relative_to(raw):
            continue
        if path not in digests:
            digests[path] = source_digest(path)
        meta.update(document_key=path.relative_to(raw).as_posix(), source_digest=digests[path])
        for keys in (doc.excluded_embed_metadata_keys, doc.excluded_llm_metadata_keys):
            keys.extend(k for k in ("file_path", "document_key", "source_digest") if k not in keys)


def _source_key(meta: dict, raw_root: Path) -> str:
    key = meta.get("document_key")
    if isinstance(key, str) and key:
        return key.replace("\\", "/")
    if meta.get("file_path"):
        try:
            return Path(meta["file_path"]).resolve().relative_to(raw_root).as_posix()
        except (OSError, ValueError, RuntimeError):
            pass
    return ""


def _current_digest(raw: Path, key: str) -> str | None:
    try:
        path = (raw / key).resolve(strict=True)
        if path.is_relative_to(raw) and path.relative_to(raw).as_posix() == key and path.is_file():
            return source_digest(path)
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _checkpoint(storage_dir: Path, raw: Path) -> dict[str, str]:
    """老索引的纯文本节点没有摘要，仅接受同一索引完整发布时的来源记录。"""
    from .storage import _read_embedding_checkpoint

    data = _read_embedding_checkpoint(storage_dir)
    if not data:
        return {}
    try:
        if data.get("signature") is not None:
            meta = json.loads((storage_dir / "meta.json").read_bytes())
            if meta.get("signature") != data["signature"]:
                return {}
        return {
            key: row["source_hash"]
            for key, row in data["sources"].items()
            if isinstance(row, dict) and row.get("completed") is True
            and isinstance(row.get("path"), str)
            # Windows 盘符和父目录大小写可能改变，库内相对路径仍要求逐字匹配。
            and (path := Path(row["path"])).is_relative_to(raw)
            and path.relative_to(raw).as_posix() == key
            and isinstance(row.get("source_hash"), str)
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _verified_view(hit: Any, key: str, digest: str) -> Any:
    """只补充本次检索的返回值，禁止就地修改共享节点或把本地路径送入模型。"""
    node = hit.node
    meta = node.metadata
    if meta.get("document_key") == key and meta.get("source_digest") == digest:
        return hit
    updates = {"metadata": {**meta, "document_key": key, "source_digest": digest}}
    for field in ("excluded_embed_metadata_keys", "excluded_llm_metadata_keys"):
        keys = list(getattr(node, field))
        keys.extend(k for k in ("file_path", "document_key", "source_digest") if k not in keys)
        updates[field] = keys
    return hit.model_copy(update={"node": node.model_copy(update=updates)})


def _order(query: str, hits: list[Any]) -> list[Any]:
    query = query.strip()
    # 关键词完全命中时，封面出现的书名不应压过例题正文。
    if re.fullmatch(r"[\u3400-\u9fff]{2,16}", query):
        def rank(hit):
            node = hit.node
            cover = node.metadata.get("page_label") == "封面" or bool(
                re.search(r"^\s*封面[：:]", node.text, re.M)
            )
            if cover:
                return 3
            if query not in node.text:
                return 2
            return 0 if re.search(r"例题|[=＝]", node.text) else 1

        return sorted(hits, key=rank)
    return hits


def current_hits(
    candidates: list[Any], raw_root: Path, storage_dir: Path,
    query: str, top_k: int, document_keys: list[str] | None,
) -> tuple[list[Any], bool]:
    """在组装 answer、content、sources 前一起过滤，防止路径复用带回已失效的正文。"""
    raw = raw_root.resolve()
    keys = None if document_keys is None else {key.replace("\\", "/") for key in document_keys}
    checkpoint = None
    digest = lru_cache(maxsize=None)(_current_digest)
    current = []
    stale = False
    seen = set()
    for hit in candidates:
        node = hit.node
        meta = node.metadata or {}
        key = _source_key(meta, raw)
        if not key or (keys is not None and key not in keys):
            stale = True
            continue
        if meta.get("page_status") == "needs_ocr" or not node.text.strip():
            continue
        expected = meta.get("source_digest") or meta.get("source_document_id")
        if not expected:
            if checkpoint is None:
                checkpoint = _checkpoint(storage_dir, raw)
            expected = checkpoint.get(key)
        if not expected or digest(raw, key) != expected:
            stale = True
            continue
        # 同正文副本只占一个位置。保留同一页的不同切片和独立图像。
        identity = (expected, meta.get("page_index"), meta.get("visual_asset_id"), node.text)
        if identity not in seen:
            current.append(_verified_view(hit, key, expected))
            seen.add(identity)
    from .exercise_spans import exercise_spans

    spans = exercise_spans(query, current, storage_dir, raw, document_keys, top_k)
    if spans is not None:
        # 明确题号未找到或存在歧义时不退回无关正文。
        return spans, stale
    return _order(query, current)[:top_k], stale
