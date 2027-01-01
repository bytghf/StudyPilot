"""聊天检索只接受本轮资料清单中相同库、路径和版本的证据。"""

from __future__ import annotations

import asyncio
from contextlib import ExitStack, asynccontextmanager

from deeptutor.services.material_access import (
    Material,
    MaterialDenied,
    current_materials,
    is_local_endpoint,
    material_scope,
    unresolved_sources,
)

from .kb_scope import document_scope


def _store_name(kb_ref):
    from deeptutor.multi_user.knowledge_access import resolve_kb

    resource = resolve_kb(kb_ref, require_write=False)
    return ("共享库-" if resource.assigned else "") + resource.name


def matches_sources(kb_ref, sources):
    """限定路径后再核对证据。未通过的整批丢弃，避免对应正文残留。"""
    bound = {ref for ref in current_materials() if ref.kb}
    if not bound:
        return True  # 非聊天本地检索。空授权上下文仍由 01 的发送检查拒绝。
    if not sources:
        return False
    try:
        name = _store_name(kb_ref)
        for row in sources:
            if not isinstance(row, dict) or row.get("kb_name") != kb_ref:
                return False
            key = row.get("document_key") or row.get("file_name")
            digest = row.get("source_digest") or row.get("source_document_id")
            if Material.version(key, digest, kb=name) not in bound:
                return False
            if row.get("source_document_id") and row["source_document_id"] != digest:
                return False
    except Exception:
        return False
    return True


def _one_file(scope):
    from deeptutor.multi_user.knowledge_access import resolve_kb_document_path

    try:
        path = resolve_kb_document_path(scope.kb, scope.path)
        if not path:
            return {}
        digest = Material.file(path).sha256
        if scope.digest and scope.digest != digest:
            return {}
        return {Material.version(scope.path, digest, kb=_store_name(scope.kb)): path}
    except (MaterialDenied, OSError, ValueError, PermissionError):
        return {}


@asynccontextmanager
async def kb_turn(context, config):
    """正式会话复用 01 的冻结清单。直接运行聊天管线时也覆盖整轮而非单次工具调用。"""
    endpoint = getattr(config, "effective_url", None) or getattr(config, "base_url", None)
    active = [item for item in current_materials() if item.kb]
    if not context.knowledge_bases or active or unresolved_sources() or is_local_endpoint(endpoint):
        yield
        return

    from deeptutor.services.session.material_context import bind_documents, collect_documents

    with ExitStack() as stack:
        scope = document_scope(context)
        if scope:
            originals = await asyncio.to_thread(_one_file, scope) if scope.admitted(context.knowledge_bases) else {}
            stack.enter_context(material_scope(
                originals, verify=lambda: _one_file(scope) == originals, originals=originals
            ))
        else:
            payload = {"knowledge_bases": list(context.knowledge_bases), "content": context.user_message}
            docs = await asyncio.to_thread(collect_documents, payload, chat=True)
            bind_documents(stack, docs, payload)
        yield
