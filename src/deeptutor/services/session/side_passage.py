"""Anchor a sidebar discussion in its visible, authorized parent branch."""
from __future__ import annotations

import asyncio

from deeptutor.services.material_access import MaterialDenied
from .material_context import collect_documents, _history_sources
from .quote_attachments import is_quote, read_quotes
from .source_inventory import load_source_user_messages


async def resolve_passage(store, context, records, session_id):
    from ._turn_runtime_shared import _selection_is_grounded, _side_chat_transcript

    parent = context["parent_session_id"]
    message_id = context["quoted_message_id"]
    if (parent == session_id or len(records) > 1 or any(
            not is_quote(r) or r.get("url") or not r.get("base64") for r in records)):
        raise MaterialDenied()
    leaf = context.get("source_message_id") or message_id
    path = await store.get_messages_for_context(parent, leaf)
    target = next((i for i, row in enumerate(path) if str(row["id"]) == str(message_id)), None)
    if target is None or path[target].get("role") != "assistant":
        raise MaterialDenied()
    answer = path[target].get("content", "")
    users = await load_source_user_messages(store, parent, message_id)
    if not users:
        raise MaterialDenied()
    source = users[-1]
    snapshot = (source.get("metadata") or {}).get("request_snapshot") or {}
    if snapshot.get("materialUnresolved") is not False or source.get("attachments"):
        raise MaterialDenied()
    # Recheck the exact documents used by the answer on every sidebar turn.
    doc = snapshot.get("kbDocumentScope")
    libraries = snapshot.get("knowledgeBases") or []
    documents = None
    if libraries:
        args = {"knowledge_bases": libraries}
        if doc:
            args["kb_document_scope"] = doc
        documents = await asyncio.to_thread(collect_documents, args, chat=True)
        if not documents or not documents[0] or (doc and not documents[2].get("kb_document_scope")):
            raise MaterialDenied()
    originals = set(documents[0]) if documents else set()
    if _history_sources(source, originals) != originals:
        raise MaterialDenied()

    # Include exchanges on the same branch, excluding unverifiable sources,
    # other documents, uploads and hidden branches. Keep the focus pair even
    # when the learner selected a sentence far above the current scroll point.
    allowed = []
    include = False
    focus = None
    for i, row in enumerate(path):
        if row["role"] == "user":
            refs = _history_sources(row, originals)
            include = refs == originals or refs == set()
        if include and row["role"] in ("user", "assistant"):
            if i == target:
                focus = len(allowed)
            allowed.append(row)
    if focus is None:
        raise MaterialDenied()
    transcript = _side_chat_transcript(allowed)
    if not any(answer[:120] in item["content"] for item in transcript):
        transcript = _side_chat_transcript(allowed[:focus + 1])
    context["conversation_messages"] = transcript

    anchor = [str(parent), str(message_id)]
    previous = await store.get_messages_for_context(session_id, None)
    verified_ids = {str(row["id"]) for row in previous if row["role"] == "user"
                    and (row.get("metadata") or {}).get("study_passage") == anchor}
    history = await load_source_user_messages(store, session_id, None)
    if any(str(row["id"]) not in verified_ids for row in history):
        raise MaterialDenied()
    if records:
        texts = read_quotes(records)
    elif history:
        texts = read_quotes(history[0].get("attachments") or [])
    else:
        texts = []
    if len(texts) != 1 or len(texts[0]) > 3000 or not _selection_is_grounded(answer, texts[0]):
        raise MaterialDenied()
    return anchor, documents, texts[0], verified_ids
