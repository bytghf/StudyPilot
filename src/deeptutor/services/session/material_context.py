"""Resolve identities from the server's own bytes before constructing a chat prompt."""
from __future__ import annotations

import base64
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

from deeptutor.services.material_access import (
    Material, MaterialDenied, current_materials, material_scope, require_access,
)

# These references have no independently verifiable original in an ordinary chat.
_UNVERSIONED = (
    "reading_references", "book_references", "notebook_references", "history_references",
    "partner_group_references", "question_notebook_references", "memory_references",
    "selection_tutor_context", "reading_selection", "reading_material_id", "timed_media_id",
    "note_document_id", "mastery_path_id", "followup_question_context",
)


def _attachment(item, store, session_id, *, restore=None):
    name = item.get("filename") or ""
    url, data = item.get("url"), item.get("base64")
    if url:
        # Refuse two different sources, external URLs and references to another session.
        from deeptutor.services.workspace.context import workspace_url

        if data or not isinstance(url, str):
            raise MaterialDenied()
        parsed = urlsplit(url)
        if (parsed.scheme or parsed.netloc or parsed.fragment or not url.startswith("/files/attachments/")
                or unquote(parsed.path) != f"/files/attachments/{session_id}/{item['id']}/{name}"
                or (parsed.query and url != workspace_url(parsed.path))):
            raise MaterialDenied()
        path = store.resolve_path(session_id=session_id, attachment_id=item["id"], filename=name)
        if not path:
            raise MaterialDenied()
        contents = Path(path).read_bytes()
        if restore is not None:
            restore["base64"] = base64.b64encode(contents).decode("ascii")
        return Material.bytes(name, contents)
    if not data or not isinstance(data, str):
        raise MaterialDenied()
    return Material.bytes(name, base64.b64decode(data, validate=True))


def bind_attachments(stack, records, store, session_id, *, retry_snapshot=None):
    if not records:
        return
    # 冻结首次输入。重试时正文和摘要取自同一份文件，最终检查再核验磁盘原件。
    original = [dict(row) for row in records]

    def read(*, restore=False):
        try:
            return tuple(_attachment(row, store, session_id, restore=records[i] if restore else None)
                         for i, row in enumerate(original))
        except (KeyError, ValueError, TypeError, OSError):
            return ()

    refs = read(restore=retry_snapshot is not None)
    if retry_snapshot is not None:
        try:
            expected = {Material(**row) for row in retry_snapshot["materialSources"] if not row.get("kb")}
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            raise MaterialDenied() from exc
        if not refs or set(refs) != expected or retry_snapshot.get("materialUnresolved") is not False:
            raise MaterialDenied()
    verify = (lambda: read() == refs) if any(r.get("url") for r in original) else None
    stack.enter_context(material_scope(refs, "attachment", verify=verify))


def _documents(libraries, restriction):
    from deeptutor.multi_user.knowledge_access import (
        document_root, manager_for_resource, resolve_kb, resolve_kb_document_path,
    )

    documents = {}
    selected = restriction.admitted(libraries) if restriction else libraries
    if not selected:
        raise MaterialDenied()
    for kb in selected:
        resource = resolve_kb(kb)
        entry = manager_for_resource(resource).get_kb_entry(resource.name)
        root = document_root(resource.base_dir / resource.name, entry) if entry else None
        if not root or not root.is_dir() or root.is_symlink():
            raise MaterialDenied()
        root = root.resolve(strict=True)
        if restriction:
            path = resolve_kb_document_path(kb, restriction.path)
            if not path or path.relative_to(root).as_posix() != restriction.path:
                raise MaterialDenied()
            files = [path]
        else:
            files = sorted(p for p in root.rglob("*") if p.is_file() or p.is_symlink())
        if not files:
            raise MaterialDenied()
        name = ("共享库-" if resource.assigned else "") + resource.name
        for path in files:
            if path.resolve(strict=True) != path or path.is_symlink():
                raise MaterialDenied()
            filename = path.relative_to(root).as_posix()
            digest = Material.file(path).sha256
            if restriction and restriction.digest and restriction.digest != digest:
                raise MaterialDenied()
            documents[Material.version(filename, digest, kb=name)] = path
    return documents


def collect_documents(payload, *, chat):
    """Use exactly the selector understood and enforced by the 02 retrieval pipeline."""
    libraries = payload.get("knowledge_bases") or []
    if not libraries:
        return None
    from deeptutor.agents.loop.kb_scope import document_scope

    # 顶层选择只收窄范围，文件及摘要仍由 _documents 从服务端重新核验。
    selected = ({"kb_document_scope": payload["kb_document_scope"]}
                if "kb_document_scope" in payload else {})
    selector = document_scope(SimpleNamespace(
        knowledge_bases=libraries, user_message=payload.get("content", ""), metadata=selected,
    )) if chat else None
    try:
        originals = _documents(libraries, selector)
    except Exception:
        # Inaccessible, external, unavailable or ambiguous sources can never go to the cloud.
        originals = {}

    def unchanged():
        try:
            return _documents(libraries, selector) == originals
        except Exception:
            return False

    # 过期或冲突时也向本地检索传递拒绝状态，防止回退到整库。
    metadata = {"kb_document_scope": {}} if selector else {}
    if originals and selector:
        ref = next(iter(originals))
        metadata["kb_document_scope"] = {
            "kb_name": selector.kb, "source_path": ref.filename, "source_hash": ref.sha256,
        }
    return originals, unchanged, metadata


def resolve_reader_selection(documents, scope, selection):
    """从本轮已授权且唯一的 raw 原件重取选区，核验失败时禁止改成全文检索。"""
    from deeptutor.services.rag.reader_selection import build_selection

    if not documents or len(documents[0]) != 1 or not scope:
        raise MaterialDenied()
    ((ref, path),) = documents[0].items()
    if (ref.filename, ref.sha256) != (scope["source_path"], scope["source_hash"]):
        raise MaterialDenied()
    raw = path.parents[len(Path(ref.filename).parts) - 1]
    if raw.name != "raw" or raw / ref.filename != path:
        raise MaterialDenied()
    try:
        return build_selection(raw.parent, ref.filename, ref.sha256, selection)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise MaterialDenied() from exc


def bind_documents(stack, documents, payload):
    if any(payload.get(key) for key in _UNVERSIONED):
        stack.enter_context(material_scope([], "attachment"))
    if not documents:
        return {}
    originals, unchanged, metadata = documents
    stack.enter_context(material_scope(originals, verify=unchanged, originals=originals))
    return metadata


def _history_sources(row, active):
    metadata = row.get("metadata") or {}
    snapshot = metadata.get("request_snapshot") or metadata.get("requestSnapshot")
    if not isinstance(snapshot, dict) or snapshot.get("materialUnresolved"):
        return None
    raw = snapshot.get("materialSources", [])
    refs = {Material(**item) for item in raw}
    if any(item.kb and item not in active for item in refs):
        return None
    if (snapshot.get("knowledgeBases") or snapshot.get("knowledge_bases")) and not any(r.kb for r in refs):
        return None
    if (row.get("attachments") or snapshot.get("attachments")) and not any(not r.kb for r in refs):
        return None
    if any(snapshot.get(key) for key in snapshot if key.endswith("References")):
        return None
    return refs


def document_history_ids(users, documents, scope):
    """只接受本分支中能证明仅使用同一版本原件的普通问答。历史附件授权不等于本轮选择。"""
    if not scope or not documents or len(documents[0]) != 1:
        return set()
    original, = documents[0]
    if (original.filename, original.sha256) != (scope["source_path"], scope["source_hash"]):
        return set()
    allowed = set()
    # 遇到无法核验的一轮就停止。跳过它再找更早的题号会让“第二问”指向旧题。
    for row in reversed(users):
        if row.get("id") is None or row.get("attachments"):
            break
        try:
            metadata = row.get("metadata") or {}
            snapshot = metadata.get("request_snapshot") or metadata.get("requestSnapshot")
            if not isinstance(snapshot, dict) or (
                snapshot.get("kbDocumentScope") != scope
                or snapshot.get("knowledgeBases") != [scope["kb_name"]]
                or snapshot.get("materialUnresolved") is not False
                or snapshot.get("attachments")
                or snapshot.get("capability") not in (None, "", "chat")
                or snapshot.get("readingMaterialId") or snapshot.get("noteDocumentId")
                or snapshot.get("masteryPathId") or snapshot.get("timedMediaId")
                or _history_sources(row, {original}) != {original}
            ):
                break
        except (AttributeError, TypeError, ValueError, MaterialDenied):
            break
        allowed.add(str(row["id"]))
    return allowed


def bind_history(stack, users, store=None, session_id=None):
    """Ignore unverifiable turns and any later replies which may have summarized them."""
    allowed = []
    active = set(current_materials())
    attachments = set()
    stale = False
    for row in users:
        try:
            snapshot = (row.get("metadata") or {}).get("request_snapshot") or {}
            if stale and "materialSources" not in snapshot:
                continue
            refs = _history_sources(row, active)
        except (TypeError, ValueError, AttributeError, MaterialDenied):
            refs = None
        if refs is None:
            stale = True
            continue
        if store is not None:
            try:
                # Prior images and files can be reopened by the source inventory.
                # A replaced attachment must not inherit its predecessor's grant.
                stored = [dict(item, base64="") for item in row.get("attachments") or [] if item.get("url")]
                if any(_attachment(item, store, session_id) not in refs for item in stored):
                    stale = True
                    continue
            except (AttributeError, KeyError, ValueError, OSError, TypeError):
                stale = True
                continue
        attachments.update(r for r in refs if not r.kb)
        allowed.append(row)
    if attachments:
        stack.enter_context(material_scope(attachments, "attachment"))
    return allowed, len(allowed) != len(users)


def snapshot_sources():
    from deeptutor.services.material_access import unresolved_sources

    return {
        "materialSources": [asdict(item) for item in current_materials()],
        "materialUnresolved": unresolved_sources(),
    }


def check_selection(config):
    require_access(getattr(config, "effective_url", None) or getattr(config, "base_url", None),
                   getattr(config, "model", None), "chat")
