"""Long-turn previews must retain usable references without storing excerpts."""
import asyncio
import json
from types import SimpleNamespace

from deeptutor.services.session.event_preview import (
    MAX_TRACE_PREVIEW_BYTES,
    MAX_TRACE_PREVIEW_EVENTS,
    compact_trace_preview,
)
from deeptutor.services.session.pocketbase_store import PocketBaseSessionStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _events(count, length=0):
    row = {
        "type": "rag", "kb_name": "course", "content": "do not copy",
        "source_ref": {
            "document_key": "题目.pdf", "source_digest": "a" * 64,
            "page_index": 1, "kb_ref": "course", "page_count": 3,
        },
        "reader_selection": {"kind": "text", "page": 2, "start": 1, "end": 9},
    }
    events = [
        {"type": "sources", "content": "do not copy", "metadata": {"sources": [row]}},
        {"type": "tool_result", "metadata": {"ask_user": {"title": "choose"}}},
        {"type": "tool_call", "metadata": {"trace_kind": "user_input"}, "content": "input"},
        *({"type": "result", "content": "x" * length} for _ in range(count)),
        {"type": "result", "content": "answer"},
        {"type": "done"},
    ]
    return [dict(event, seq=i) for i, event in enumerate(events, 1)]


def _verify(preview):
    assert len(preview) <= MAX_TRACE_PREVIEW_EVENTS
    assert sum(len(json.dumps(item, ensure_ascii=False).encode()) for item in preview) <= MAX_TRACE_PREVIEW_BYTES
    assert "do not copy" not in json.dumps(preview)
    assert preview[0]["type"] == "sources"
    source, = preview[0]["metadata"]["sources"]
    assert source["document_key"] == "题目.pdf" and source["page_index"] == 1
    assert source["reader_selection"] == {"kind": "text", "page": 2, "start": 1, "end": 9}
    assert [item["seq"] for item in preview] == sorted({item["seq"] for item in preview})
    assert preview[-2]["content"] == "answer" and preview[-1]["type"] == "done"


def test_late_results_do_not_hide_selection_or_interaction():
    preview, omitted = compact_trace_preview(_events(260))
    assert omitted and len(preview) == MAX_TRACE_PREVIEW_EVENTS
    _verify(preview)
    assert preview[1]["metadata"]["ask_user"] and preview[2]["content"] == "input"


def test_projection_survives_byte_limit_and_keeps_last_result():
    preview, omitted = compact_trace_preview(_events(16, 15000))
    assert omitted
    _verify(preview)
    assert preview[1]["metadata"]["ask_user"] and preview[2]["content"] == "input"


def test_sqlite_reopens_long_pdf_answer(tmp_path):
    path = tmp_path / "long.db"
    store = SQLiteSessionStore(path)
    sid = asyncio.run(store.ensure_session(None))["id"]
    tid = asyncio.run(store.begin_turn(sid, capability="chat"))["id"]
    mid = asyncio.run(store.add_message(sid, "assistant", "answer"))
    events = _events(260)
    asyncio.run(store.append_turn_events(tid, events))
    asyncio.run(store.link_turn_message(tid, mid))
    asyncio.run(store.transition_turn(tid, "completed"))
    reopened = SQLiteSessionStore(path)
    msg, = asyncio.run(reopened.get_session_with_messages(sid))["messages"]
    assert msg["trace"]["total"] == len(events) and msg["trace"]["truncated"]
    _verify(msg["events"])
    assert msg["events"][1]["metadata"]["ask_user"] and msg["events"][2]["content"] == "input"
    assert len(asyncio.run(reopened.get_turn_events(tid))) == len(events)


def test_pocketbase_early_source_survives_full_results_page():
    events = _events(260)
    rows = [SimpleNamespace(type=e["type"], seq=e["seq"], metadata_json=e.get("metadata", {}),
                            content=e.get("content", "")) for e in events]

    class Table:
        def get_list(self, page, per_page, query_params):
            assert page == 1 and per_page <= MAX_TRACE_PREVIEW_EVENTS
            if 'type="sources"' in query_params["filter"]:
                return SimpleNamespace(items=rows[:1], total_items=1)
            ordered = rows if query_params["sort"] == "seq" else rows[::-1]
            return SimpleNamespace(items=ordered[:per_page], total_items=len(rows))

    preview, trace = PocketBaseSessionStore()._trace_preview(
        SimpleNamespace(collection=lambda _: Table()), session_id="s", turn_id="turn-1"
    )
    assert trace["total"] == len(events)
    _verify(preview)
