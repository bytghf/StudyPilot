"""显式删除后的本地索引压缩。调用方持有库写锁，本模块不触碰原件或历史版本。"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from llama_index.core import StorageContext
from llama_index.core.vector_stores.simple import DEFAULT_VECTOR_STORE, SimpleVectorStore
import numpy as np

from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.rag.index_versioning import (
    EmbeddingSignature,
    list_kb_versions,
    resolve_storage_dir_for_read,
    resolve_storage_dir_for_rebuild,
    write_version_meta,
)

from . import storage, vector_store

logger = logging.getLogger(__name__)


def _require_absent(raw: Path, key: str) -> None:
    """单独确认目标确已移除，目录不可访问和权限错误均不能作为删除证据。"""
    path = raw / key
    if (
        not key or path.parent.resolve(strict=True) != path.parent
        or path.relative_to(raw).as_posix() != key or ".." in path.parts
    ):
        raise ValueError("Invalid document key")
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise ValueError("Source still present")


def _open(path: Path, width: int) -> tuple[StorageContext, Any, dict]:
    """读取独立存储副本。绕过模型配置、向量服务和查询缓存。"""
    options = {}
    if vector_store.detect_backend(path) == vector_store.BACKEND_FAISS:
        # 指定 FAISS 主存储后 LlamaIndex 不再自动加载其他命名空间。若有
        # 未知的附加索引，保留原版，不发布会丢失该索引的副本。
        known = {vector_store.DEFAULT_VECTOR_STORE_FILENAME, "image__vector_store.json"}
        if any(p.name not in known for p in path.glob("*vector_store.json")):
            raise ValueError("Unsupported vector namespace")
        cls = vector_store._cosine_faiss_cls()
        if not cls:
            raise RuntimeError("FAISS unavailable")
        options["vector_store"] = cls.from_persist_dir(str(path))
        image = path / "image__vector_store.json"
        if image.exists():
            options["image_store"] = SimpleVectorStore.from_persist_path(str(image))
    context = StorageContext.from_defaults(persist_dir=str(path), **options)
    [struct] = context.index_store.index_structs()
    mapping = struct.nodes_dict
    nodes = context.docstore.docs
    if (
        struct.doc_id_dict or struct.embeddings_dict or len(mapping) != len(nodes)
        or set(mapping.values()) != nodes.keys()
    ):
        raise ValueError("Ambiguous node mapping")
    for name, store in context.vector_stores.items():
        if name != DEFAULT_VECTOR_STORE and store.data.embedding_dict:
            raise ValueError("Unsupported auxiliary vectors")
    store = context.vector_store
    if isinstance(store, SimpleVectorStore):
        data = store.data.embedding_dict
        if mapping.keys() != data.keys() or (width and any(len(v) != width for v in data.values())):
            raise ValueError("Invalid simple vectors")
        storage._validate_embedding_dict(data, label="default")
    else:
        client = store.client
        if (
            len(mapping) != client.ntotal or (width and client.d != width)
            or any(str(i) not in mapping for i in range(client.ntotal))
        ):
            raise ValueError("Invalid FAISS mapping")
    return context, struct, nodes


def _prune(context: StorageContext, struct: Any, removed: set[str]) -> None:
    mapping = struct.nodes_dict
    store = context.vector_store
    if isinstance(store, SimpleVectorStore):
        store.delete_nodes(node_ids=[k for k, v in mapping.items() if v in removed])
        struct.nodes_dict = {k: v for k, v in mapping.items() if v not in removed}
    else:
        import faiss

        client = store.client
        # FAISS Flat 删除后会连续重排，行号必须按原向量顺序重建，不能按字典顺序。
        rows = [mapping[str(i)] for i in range(client.ntotal)]
        mask = np.array([node in removed for node in rows], dtype=bool)
        if isinstance(client, faiss.IndexHNSWFlat):
            # HNSW 不支持直接删行。按块拷贝既有向量，保持图参数及原始向量精度。
            rebuilt = faiss.clone_index(client)
            rebuilt.reset()
            for start in range(0, client.ntotal, 1024):
                keep = ~mask[start : start + 1024]
                if keep.any():
                    rebuilt.add(client.reconstruct_n(start, len(keep))[keep])
            context.vector_stores[DEFAULT_VECTOR_STORE] = type(store)(faiss_index=rebuilt)
        elif not isinstance(client, faiss.IndexFlat) or client.remove_ids(
            np.flatnonzero(mask).astype("int64")
        ) != len(removed):
            raise ValueError("Unsupported FAISS deletion")
        retained = (node for node in rows if node not in removed)
        struct.nodes_dict = {str(i): node for i, node in enumerate(retained)}
    for node_id in removed:
        context.docstore.delete_document(node_id)
    context.index_store.add_index_struct(struct)


def _copy_catalogs(source: Path, target: Path, key: str) -> None:
    # 旧正文节点可能只在已发布的检查点里有摘要，保留其他资料的版本依据。
    pages = source / "source_pages.json"
    if pages.is_file():
        catalog = json.loads(pages.read_bytes())
        catalog["pages"] = [p for p in catalog["pages"] if Path(p["document_key"]).as_posix() != key]
        atomic_write_json(target / pages.name, catalog)
    checkpoint = storage._read_embedding_checkpoint(source)
    if checkpoint is not None:
        checkpoint["sources"].pop(key, None)
        atomic_write_json(target / ".embedding-checkpoint.json", checkpoint)


def compact_deleted_document(
    kb_dir: Path, document_key: str, signature_hash: str | None
) -> dict[str, Any]:
    """只有原件已删除、绑定明确、结构验证通过且基线未改变时，才发布新活动版本。"""
    outcome = dict(status="deferred", removed_nodes=0, remaining_nodes=None, version=None,
                   reason="索引清理暂缓，请检查后重建索引。")
    candidate = None
    try:
        kb_dir = kb_dir.resolve(strict=True)
        raw = kb_dir / "raw"
        _require_absent(raw, document_key)
        ready = [v for v in list_kb_versions(kb_dir) if v["ready"]]
        if not ready:
            return {**outcome, "status": "noop", "reason": "尚无活动索引。"}
        selected = next((v for v in ready if v.get("signature") == signature_hash), None)
        if (
            not selected or selected["layout"] != "flat"
            or selected.get("provider") not in (None, "", "llamaindex")
        ):
            return {**outcome, "reason": "无法确认活动索引，请重建后检查。"}
        signature = EmbeddingSignature(
            binding=selected["binding"], model=selected["model"], dimension=selected["dimension"],
            base_url=selected["base_url"], api_version=selected["api_version"],
            role_semantics=selected.get("role_semantics", ""),
        )
        source = Path(selected["storage_path"])
        if (
            signature.hash() != signature_hash or source.resolve(strict=True) != source
            or resolve_storage_dir_for_read(kb_dir, signature) != source
        ):
            raise ValueError("Uncertain binding")
        width = signature.dimension or selected.get("observed_dimension", 0)
        context, struct, nodes = _open(source, width)
        removed = {
            node_id for node_id, node in nodes.items()
            if storage._source_key(node.metadata, raw) == document_key
        }
        if not removed:
            return {**outcome, "status": "noop", "remaining_nodes": len(nodes),
                    "version": source.name, "reason": "该资料未出现在活动索引。"}
        retained = nodes.keys() - removed
        del nodes
        _prune(context, struct, removed)
        candidate = resolve_storage_dir_for_rebuild(kb_dir, signature, publication_guard=True)
        context.persist(persist_dir=str(candidate))
        _copy_catalogs(source, candidate, document_key)
        if retained:
            # 新目录只写当前节点。可选 BM25 缺失时仍可由新 docstore 惰性重建。
            storage._persist_bm25_sidecar(context, candidate, record_snapshot=True)
        del context
        _, checked, actual = _open(candidate, width)
        if actual.keys() != retained or checked.nodes_dict != struct.nodes_dict:
            raise ValueError("Persisted mapping changed")
        if resolve_storage_dir_for_read(kb_dir, signature) != source:
            raise ValueError("Active version changed")
        _require_absent(raw, document_key)
        write_version_meta(
            kb_dir, signature, candidate,
            inferred_dimension=bool(selected.get("inferred_dimension")),
            inferred_from_version=selected.get("inferred_from_version"),
            inference_token=selected.get("inference_token"),
            observed_dimension=selected.get("observed_dimension"),
        )
        return dict(status="compacted", removed_nodes=len(removed), remaining_nodes=len(retained),
                    version=candidate.name, reason="")
    except Exception as exc:
        logger.warning("资料已移除，活动索引清理暂缓 (%s)", type(exc).__name__)
        if candidate is not None and not (candidate / "meta.json").exists():
            try:
                (candidate / ".embedding-checkpoint.json").unlink(missing_ok=True)
                storage.cleanup_failed_version_dir(candidate)
            except OSError:
                logger.warning("未发布的清理目录保留待检查。")
        return outcome
