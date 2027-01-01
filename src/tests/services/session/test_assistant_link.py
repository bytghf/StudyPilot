"""用确定的事务停顿复验首轮原文引用、历史兼容和消息替换。"""
from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turns.executor import _persist_assistant_message

MARKER = {"kind": "text", "page": 2, "start": 15, "end": 98}
KB = "account:kb:studyqa"
SOURCE = {
    "type": "sources",
    "source": "chat",
    "metadata": {
        "trace_kind": "sources",
        "sources": [{
            "type": "rag",
            "kb_name": KB,
            "source_ref": {
                "kb_ref": KB, "document_key": "甲卷.pdf",
                "source_digest": "a" * 64, "page_index": 1,
            },
            "reader_selection": MARKER,
        }],
    },
}


class AssistantLinkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.store = SQLiteSessionStore(self.db)
        self.sid = (await self.store.create_session())["id"]
        self.turn = (await self.store.begin_turn(self.sid, capability="chat"))["id"]
        self.user = await self.store.add_message(self.sid, "user", "问题")
        self.fields = dict(session_id=self.sid, parent_message_id=self.user, content="答案", events=[])

    async def test_first_visible_reply_has_source_and_full_trace(self):
        store = self.store
        await store.append_turn_events(self.turn, [
            SOURCE, *[dict(type="content", content="片段") for _ in range(512)],
        ])
        observer = SQLiteSessionStore(self.db)
        loop = asyncio.get_running_loop()
        entered, release = asyncio.Event(), threading.Event()
        link = store._link_turn_message_in_transaction

        def paused(conn, turn, message):
            self.assertTrue(conn.in_transaction)
            self.assertEqual(conn.execute(
                "SELECT content FROM messages WHERE id = ?", (message,)
            ).fetchone()["content"], "答案")
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(10):
                raise TimeoutError("等待独立读连接超时")
            return link(conn, turn, message)

        with patch.object(store, "_link_turn_message_in_transaction", paused):
            task = asyncio.create_task(_persist_assistant_message(store, self.turn, **self.fields))
            try:
                await asyncio.wait_for(entered.wait(), 5)
                during = await observer.get_session_with_messages(self.sid)
                self.assertEqual([r["id"] for r in during["messages"]], [self.user])
                self.assertIsNone((await observer.get_turn(self.turn))["assistant_message_id"])
            finally:
                release.set()
                mid = await task
        # 完成状态和 DONE 尚未提交，第一次可见的助手行已经可以核对来源。
        current = (await observer.get_messages(self.sid))[-1]
        self.assertEqual(current["trace"]["turn_id"], self.turn)
        self.assertEqual(current["events"][0]["metadata"]["sources"][0]["reader_selection"], MARKER)
        await store.append_turn_event(self.turn, {"type": "done"})
        await store.transition_turn(self.turn, "completed")
        reopened = SQLiteSessionStore(self.db)
        page1 = await reopened.get_message_trace(self.sid, mid)
        self.assertFalse(page1["complete"])
        self.assertEqual(page1["events"][0]["metadata"]["sources"], SOURCE["metadata"]["sources"])
        page2 = await reopened.get_message_trace(self.sid, mid, after_seq=page1["next_seq"])
        self.assertTrue(page2["complete"])
        self.assertEqual(len(page1["events"] + page2["events"]), 514)

    async def test_reload_crosses_turn_end(self):
        finish = self.store
        reader = SQLiteSessionStore(self.db)
        get_messages = reader.get_messages
        reads = []

        async def concurrent_finish(sid):
            rows = await get_messages(sid)
            reads.append(len(rows))
            if len(reads) == 1:
                await finish.append_turn_events(self.turn, [SOURCE, {"type": "done"}])
                await _persist_assistant_message(finish, self.turn, **self.fields)
                await finish.transition_turn(self.turn, "completed")
            return rows

        with patch.object(reader, "get_messages", concurrent_finish):
            result = await reader.get_session_with_messages(self.sid)
        self.assertEqual(reads, [1, 2])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["active_turns"], [])
        self.assertEqual(result["messages"][-1]["events"][0]["type"], "sources")

    async def test_failed_association_rolls_back_insert_and_replacement(self):
        store = self.store
        mid = await _persist_assistant_message(store, self.turn, **self.fields)
        other = (await store.create_session())["id"]
        foreign = (await store.begin_turn(other, capability="chat"))["id"]
        for tid in (foreign, self.turn, "missing"):
            with self.assertRaises(ValueError):
                await _persist_assistant_message(
                    store, tid, **self.fields, replace_assistant_message_id=mid
                )
            rows = await store.get_messages(self.sid)
            self.assertEqual([r["id"] for r in rows], [self.user, mid])
            self.assertEqual(rows[-1]["trace"]["turn_id"], self.turn)
        await store.transition_turn(self.turn, "completed")
        retry = (await store.begin_turn(self.sid, capability="chat"))["id"]
        new = await _persist_assistant_message(
            store, retry, **self.fields, replace_assistant_message_id=mid
        )
        self.assertEqual([r["id"] for r in await store.get_messages(self.sid)], [self.user, new])
        self.assertEqual((await store.get_turn(retry))["assistant_message_id"], new)

    async def test_legacy_and_other_backends(self):
        mid = await self.store.add_message(self.sid, "assistant", "旧消息", events=[SOURCE])
        legacy = (await self.store.get_session_with_messages(self.sid))["messages"][-1]
        self.assertIsNone(legacy["trace"]["turn_id"])
        self.assertEqual(legacy["events"][0]["type"], "sources")
        self.assertTrue((await self.store.get_message_trace(self.sid, mid))["complete"])
        other = SimpleNamespace(
            add_message=AsyncMock(return_value="text-id"),
            link_turn_message=AsyncMock(return_value=True),
        )
        self.assertEqual(await _persist_assistant_message(other, self.turn, **self.fields), "text-id")
        other.add_message.assert_awaited_once_with(role="assistant", **self.fields)
        other.link_turn_message.assert_awaited_once_with(self.turn, "text-id")
