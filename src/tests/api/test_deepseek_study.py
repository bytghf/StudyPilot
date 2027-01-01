"""No outbound requests, real accounts, personal documents or saved keys."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx

from deeptutor.api.routers.study_key import router
from deeptutor.services import budget, study_deepseek as provider
from deeptutor.services.config.model_catalog import get_model_catalog_service, redact_catalog_secrets
from deeptutor.services.practice import study_memory, subject_files, study_topics
from deeptutor.services.practice.question_memory import profile
from deeptutor.services.practice.subject_recall import for_turn
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turns import deepseek_study as tutor
from deeptutor.services.session.turns.study_reader import CourseReader
from deeptutor.services.workspace.context import WorkspaceScope, workspace_context


def sse(*items, finish="stop"):
    chunks = [{"choices": [{"delta": item}]} for item in items]
    chunks += [{"choices": [{"delta": {}, "finish_reason": finish}]},
               {"choices": [], "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25}}]
    return httpx.Response(200, text="".join("data: " + json.dumps(x) + "\n\n" for x in chunks)
                          + "data: [DONE]\n\n")


class StudyTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.key = "sk-" + uuid4().hex
        self.enterContext(patch.object(provider, "KEY_FILE", self.folder / "deepseek.dpapi"))
        self.enterContext(patch.object(budget, "get_store", return_value=budget.BudgetStore(self.folder / "budget.db")))
        self.requests = []
        self.replies = []
        original = httpx.AsyncClient

        def send(request):
            self.assertEqual(str(request.url), "https://api.deepseek.com/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer " + self.key)
            self.assertNotIn(self.key, request.content.decode())
            data = json.loads(request.content)
            self.assertEqual(data["model"], "deepseek-flash")
            self.requests.append(data)
            return self.replies.pop(0)

        def local_client(**kwargs):
            self.assertIs(kwargs["trust_env"], False)
            self.assertIs(kwargs["follow_redirects"], False)
            return original(transport=httpx.MockTransport(send), **kwargs)
        self.enterContext(patch.object(tutor.httpx, "AsyncClient", local_client))

    def configure(self):
        self.enterContext(patch.object(provider, "read_key", return_value=self.key))

    async def test_missing_key_never_contacts_a_model(self):
        for mode in ({}, {"identify": True}, {"maintenance": True}):
            with self.assertRaisesRegex(RuntimeError, "API Key"):
                await tutor.answer("test", **mode)
        self.assertFalse(self.requests)

    def test_settings(self):
        backend = FastAPI()
        backend.include_router(router)
        client = TestClient(backend, base_url="http://127.0.0.1:8002", client=("127.0.0.1", 3000))
        headers = {"origin": "http://127.0.0.1:3783", "x-studypilot": "local-key"}
        self.assertFalse(client.get("/deepseek").json()["configured"])
        self.assertEqual(client.put("/deepseek", json={"key": self.key}).status_code, 403)
        self.assertEqual(client.put("/deepseek", headers=headers, json={"key": "bad"}).status_code, 400)
        self.assertEqual(client.put("/deepseek", headers=headers, json={"key": self.key}).status_code, 204)
        self.assertEqual(provider.read_key(), self.key)
        self.assertNotIn(self.key, provider.KEY_FILE.read_text("ascii"))
        response = client.get("/deepseek")
        self.assertTrue(response.json()["configured"])
        self.assertNotIn(self.key, response.text)
        service = get_model_catalog_service()
        catalog = service.load()
        self.assertEqual(service.get_active_profile(catalog, "llm")["binding"], "deepseek")
        self.assertNotIn(self.key, json.dumps(redact_catalog_secrets(catalog)))
        self.assertEqual(client.put("/deepseek", headers=headers, json={"key": ""}).status_code, 204)
        self.assertFalse(provider.read_key())

    def test_no_secondary_provider(self):
        self.configure()
        from deeptutor.services.llm.config import get_llm_config
        config = get_llm_config()
        provider.check_provider(config)
        from dataclasses import replace
        for bad in [dict(model="other"), dict(effective_url="https://example.org"),
                    dict(provider_name="other"), dict(api_key="other")]:
            with self.assertRaises(RuntimeError):
                provider.check_provider(replace(config, **bad))

    async def test_failed_call_does_not_switch_or_leak(self):
        self.configure()
        self.replies.append(httpx.Response(401, text=self.key))
        with self.assertRaisesRegex(RuntimeError, "API Key") as caught:
            await tutor.answer("题目")
        self.assertNotIn(self.key, str(caught.exception))
        self.assertEqual(len(self.requests), 1)

    async def test_three_tasks_use_saved_key_without_following_redirects(self):
        provider.save_key(self.key)
        other = "sk-" + uuid4().hex
        with patch.dict(os.environ, OPENAI_API_KEY=other, DEEPSEEK_API_KEY=other,
                        OPENAI_BASE_URL="https://example.invalid"):
            for mode in ({}, {"identify": True}, {"maintenance": True}):
                self.replies.append(httpx.Response(307, headers={"Location": "https://example.invalid"}))
                with self.assertRaises(RuntimeError):
                    await tutor.answer("sample", **mode)
        self.assertEqual(len(self.requests), 3)
        self.assertNotIn(other, str(self.requests))

    async def _check_key_change_during_course(self, replacement):
        provider.save_key(self.key)
        reader = CourseReader(["第一页文字", "第二页文字"], lambda: True)
        self.replies.append(sse({"tool_calls": [{"id": "page1", "index": 0,
            "function": {"name": "read_course_pages", "arguments": '{"start_page":1,"end_page":1}'}
        }]}, finish="tool_calls"))
        read = reader.read

        def read_then_change(args):
            excerpt = read(args)
            provider.save_key(replacement)
            return excerpt

        with patch.object(reader, "read", side_effect=read_then_change):
            with self.assertRaisesRegex(RuntimeError, "密钥已移除或变更") as stopped:
                await tutor.answer("解释文档", reader=reader)
        self.assertNotIn(self.key, str(stopped.exception))
        self.assertEqual(reader.numbers, {1})
        self.assertEqual(len(self.requests), 1)
        with closing(sqlite3.connect(self.folder / "budget.db")) as db:
            self.assertEqual(db.execute(
                "SELECT spent, held FROM budget_calls WHERE status='failed'"
            ).fetchall(), [(0, 0)])

    async def test_remove_key_during_course(self):
        await self._check_key_change_during_course("")

    async def test_replace_key_during_course(self):
        await self._check_key_change_during_course("sk-" + uuid4().hex)

    async def test_read_only_tool_and_stream(self):
        self.configure()
        reader = CourseReader(["第一节\n这是相关文字", "第二节\n不相关的内容"], lambda: True)
        self.replies += [
            sse({"reasoning_content": "private"},
                {"tool_calls": [{"index": 0, "id": "page1",
                                 "function": {"name": "read_course_pages", "arguments": '{"start_page":'}}]},
                {"tool_calls": [{"index": 0, "function": {"arguments": '1,"end_page":1}'}}]},
                finish="tool_calls"),
            sse({"content": "第一"}, {"content": "页"}),
        ]
        parts = []

        async def show(piece):
            parts.append(piece)
        answer = await tutor.answer("解释第一节", reader=reader, on_text=show)
        self.assertEqual("".join(parts), answer)
        self.assertEqual(answer, "第一页")
        self.assertEqual(reader.numbers, {1})
        self.assertEqual(len(self.requests[0]["tools"]), 1)
        sent = self.requests[1]["messages"]
        self.assertIn("相关文字", sent[-1]["content"])
        self.assertNotIn("不相关的内容", str(sent))
        self.assertEqual(sent[-2]["reasoning_content"], "private")

    async def test_tool_without_document_blocked(self):
        self.configure()
        self.replies.append(sse({"tool_calls": [{"id": "1", "index": 0,
                               "function": {"name": "unexpected", "arguments": "{}"}}]}, finish="tool_calls"))
        with self.assertRaisesRegex(RuntimeError, "仅允许"):
            await tutor.answer("题目")
        self.assertEqual(len(self.requests), 1)

    async def test_four_rounds_across_two_chats(self):
        self.configure()
        app = self.folder / "study"
        wid = "ws_" + uuid4().hex
        user = app / "data/user"
        home = user / "workspaces" / wid
        db = home / ".deeptutor/data/user/chat_history.db"
        db.parent.mkdir(parents=True)
        (user / ".runtime").mkdir()
        self.enterContext(patch.object(subject_files, "_APP", app))
        with closing(sqlite3.connect(user / ".runtime/workspaces.sqlite3")) as c, c:
            c.execute("CREATE TABLE workspaces(id TEXT,payload TEXT)")
            c.execute("INSERT INTO workspaces VALUES (?,?)", (wid, json.dumps(dict(
                path=str(home), study_group="408", display_name="演示", kind="workspace"))))
        store = SQLiteSessionStore(db)
        sessions = [store._create_session_sync()["id"] for _ in range(2)]
        for sid in sessions:
            store._update_session_preferences_sync(sid, {"workspace_id": wid})
        self.enterContext(workspace_context(WorkspaceScope(wid, home.parent, home)))
        payload = dict(workspace_id=wid, _content_workspace_id=wid)
        admission = {}
        for_turn(store, payload, "独立问题", sessions[0], admission)
        self.assertFalse(admission)
        profile(db, wid, {"action": "allow_recall"})
        updated = study_memory.EMPTY.replace("# 当前薄弱点与理解偏差", "# 当前薄弱点与理解偏差\n- 需区分逻辑页号和物理块号。")
        signal = dict(subject="408", topic="地址映射", kind="confused")
        for i in range(4):
            sid = sessions[i % 2]
            for_turn(store, payload, "怎么理解", sid, admission)
            self.assertTrue(admission.get("allowed"))
            meta = dict(turn_id=str(i), study_topic=True, study_memory=True, study_deepseek=True,
                        study_model=provider.MODEL, request_snapshot={"materialSources": ["sample"] if i % 2 else []})
            mid = store._add_message_sync(sid, "user", "我不懂地址转换", "chat", metadata=meta)
            with closing(sqlite3.connect(db)) as c:
                self.assertEqual(c.execute("SELECT count(*) FROM question_memory").fetchone()[0], i)
            self.replies += [sse({"content": "解释页号与块号"}), sse({"content": json.dumps(signal)})]
            if i == 3:
                self.replies.append(sse({"content": updated}))
            reply = await tutor.answer("我不懂地址转换")
            aid = store._add_message_sync(sid, "assistant", reply, "chat",
                                          metadata={"study_deepseek": True}, parent_message_id=mid)
            study_memory.schedule(db, wid, sid, aid, classify=True)
            await asyncio.wait_for(study_memory._jobs[wid], 15)
            self.assertEqual(study_memory.view(db, wid, progress=True)["pending"], (i + 1) % 4)
        self.assertEqual(len(self.requests), 9)
        self.assertEqual(self.requests[-1]["messages"][0]["content"], tutor.MEMORY)
        self.assertIn("聊天2", self.requests[-1]["messages"][1]["content"])
        self.assertIn("物理块号", for_turn(store, payload, "怎么理解", sessions[0], {}))
        with closing(sqlite3.connect(db)) as c:
            self.assertEqual(c.execute("SELECT topic FROM question_memory").fetchall(), [("地址映射",)] * 4)
        profile(db, wid, {"action": "disable_recall"})
        self.assertFalse(for_turn(store, payload, "还记得吗", sessions[0], {}))
        await study_topics.identify((db, wid, sid, aid))
        self.assertEqual(len(self.requests), 9)
