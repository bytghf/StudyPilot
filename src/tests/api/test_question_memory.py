"""Automatic local learning evidence. No personal chat history or model calls."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import practice
from deeptutor.services.practice.question_memory import profile
from deeptutor.services.session._turn_runtime_shared import _request_snapshot_metadata
from tests.api.study_legacy import SQLiteSessionStore


URL = "/api/question-notebook/practice/question-memory"
FIRST = "GBN超时后为什么要重传所有帧？"
ERROR = "我总是把页号和页内偏移量算错"


class MemoryTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.db = Path(work.name) / "messages.db"
        self.store = SQLiteSessionStore(self.db)
        self.now = 1_798_500_000
        self.sid = self.store._create_session_sync()["id"]
        self.enterContext(patch.object(practice, "get_sqlite_session_store", lambda: self.store))
        self.enterContext(patch("deeptutor.services.workspace.context.current_workspace_id", return_value=""))
        app = FastAPI()
        app.include_router(practice.router, prefix=URL.rsplit("/", 1)[0])
        self.web = self.enterContext(TestClient(app))

    def ask(self, text, *, sid=None, payload=None, cap="chat", fields=None, **options):
        metadata = _request_snapshot_metadata(
            payload=payload or {}, content=text, capability=cap, config={}, attachments=[],
            notebook_references=[], history_references=[], partner_group_references=[],
            question_notebook_references=[], book_references=[], persona="",
            memory_references=[], llm_selection=None,
        )
        metadata.update(turn_id=uuid4().hex, **(fields or {}))
        with patch("time.time", return_value=self.now):
            return self.store._add_message_sync(
                sid or self.sid, "user", text, cap, metadata=metadata, **options
            )

    def get(self):
        result = self.web.get(URL)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIn("no-store", result.headers["Cache-Control"])
        return result.json()["topics"]

    def post(self, action, item=None, expected=200):
        key = {k: item[k] for k in ("subject", "topic", "latest_id")} if item else {}
        result = self.web.post(URL, json=dict(action=action, **key))
        self.assertEqual(result.status_code, expected, result.text)
        return result.json()

    def test_reader_and_chat_followup_resolve_and_reopen(self):
        scope = {"kb_name": "demo", "source_path": "ex.pdf", "source_hash": "f"*64}
        reader = {"kb_document_scope": scope}
        self.ask(FIRST, payload={"kb_document_scope": dict(scope, selection={"text": ERROR})})
        with patch("time.time", return_value=self.now):
            self.store._add_message_sync(self.sid, "assistant", ERROR)
        self.ask("我还是没懂", payload=reader)
        row, = self.get()
        self.assertEqual((row["status"], row["topic"], row["questions"], row["mistakes"]),
                         ("confused", "GBN 超时重传", 2, 0))
        self.assertEqual([r["kind"] for r in row["recent"]], ["confused", "question"])
        self.assertNotIn(FIRST, str(row))
        self.assertNotIn(ERROR, str(row))
        self.ask("这一步我明白了", payload=reader)
        self.assertEqual(self.get()[0]["status"], "resolved")
        self.now += 86400
        self.ask(FIRST)
        self.assertEqual(self.get()[0]["status"], "observed")

    def test_followups_do_not_inherit_across_source_changes(self):
        scope = {"kb_name": "demo", "source_path": "ex.pdf", "source_hash": "a"*64}
        for change in ({"source_hash": "b"*64}, {"kb_name": "other"}, {"source_path": "other.pdf"},
                       {"selection": {"text": "another"}}):
            self.ask(FIRST, payload={"kb_document_scope": scope})
            self.ask("我还是没懂", payload={"kb_document_scope": {**scope, **change}})
        self.ask(FIRST, payload={"kb_document_scope": scope})
        self.ask("我还是没懂")
        row, = self.get()
        self.assertEqual((row["questions"], row["confused"], row["status"]), (5, 0, "observed"))

    def test_one_chain_counts_once_even_over_midnight(self):
        self.now = 1_728_000_000 + 16 * 3600 - 1
        self.ask(FIRST)
        self.now += 3
        with patch("time.time", return_value=self.now):
            self.store._add_message_sync(self.sid, "assistant", "讲解")
        self.ask("我还是没懂")
        self.ask("我还是没懂，举个例子吧")
        row, = self.get()
        self.assertEqual((row["status"], row["rounds"], row["doubt_rounds"]), ("confused", 1, 1))
        self.ask("我又做错了")
        self.ask("我又做错了")
        row, = self.get()
        self.assertEqual((row["error_rounds"], row["doubt_rounds"], row["mistakes"]), (1, 0, 2))
        self.now += 5401
        self.ask("我把GBN超时重传记错了")
        row, = self.get()
        self.assertEqual((row["error_rounds"], row["rounds"]), (2, 2))

    def test_return_after_resolution_and_ignore(self):
        self.ask(ERROR)
        self.ask("这一步我明白了")
        self.ask("页号和页内偏移量怎么求？")
        row, = self.get()
        self.assertFalse(row["returned"])
        self.assertEqual(row["priority"], 0)
        self.ask("我还是没懂")
        row, = self.get()
        self.assertTrue(row["returned"])
        self.assertEqual((row["status"], row["error_rounds"]), ("confused", 0))
        self.post("ignore", row)
        self.ask(ERROR)
        self.assertFalse(self.get()[0]["returned"])
        row, = self.get()
        self.post("resolve", row)
        self.ask(ERROR)
        self.assertTrue(self.get()[0]["returned"])

    def test_age_out_is_not_mastery_and_new_question_does_not_refresh_old_error(self):
        from deeptutor.services.practice.paper_focus import select_paper

        self.ask(ERROR)
        with patch("time.time", return_value=self.now + 30 * 86400):
            row, = self.get()
            self.assertFalse(row["stale"])
            self.assertGreater(row["priority"], 0)
        self.now += 30 * 86400 + 1
        with patch("time.time", return_value=self.now):
            row, = self.get()
            self.assertTrue(row["stale"])
            self.assertEqual((row["status"], row["mistakes"], row["priority"]), ("mistake", 1, 0))
            paper = dict(draft=dict(subject="408", items=[dict(topic="二级页表寻址")]))
            result = select_paper(paper, lambda: self.fail("不应重抽"), [row])
            self.assertEqual(result["coverage"], {"matched": 0, "considered": 0})
            self.ask("页号和页内偏移量怎么求？")
            row, = self.get()
            self.assertEqual((row["status"], row["error_rounds"], row["mistakes"]), ("observed", 0, 1))

    def test_separate_doubts_outrank_repeated_wording(self):
        self.ask("我不理解SR窗口")
        self.ask("我没弄懂")
        with patch("time.time", return_value=self.now):
            row, = self.get()
            self.ask("我不理解SR窗口", sid=self.store._create_session_sync()["id"])
            again, = self.get()
        self.assertEqual((again["status"], again["doubt_rounds"]), ("repeated", 2))
        self.assertGreater(again["priority"], row["priority"])

    def test_days_in_china_and_self_reports(self):
        self.now = 1_728_000_000 + 16 * 3600 - 1
        self.ask(FIRST)
        self.assertEqual(self.get()[0]["status"], "observed")
        self.now += 2
        self.ask(FIRST, sid=self.store._create_session_sync()["id"])
        row, = self.get()
        self.assertEqual((row["days"], row["status"], row["mistakes"]), (2, "repeated", 0))
        self.ask(ERROR)
        self.ask("你算错了")
        row, other = self.get()
        self.assertEqual((row["status"], row["questions"], row["mistakes"]), ("mistake", 1, 1))
        with self.store._connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0], 0)

    def test_ignore_undo_concurrent_change(self):
        self.ask(ERROR)
        row, = self.get()
        self.assertEqual(self.post("ignore", row)["topics"][0]["status"], "ignored")
        self.assertEqual(self.post("undo", row)["topics"][0]["status"], "mistake")
        self.assertTrue(self.post("resolve", row)["topics"][0]["manual"])
        self.ask(ERROR)
        self.post("ignore", row, 409)
        self.assertEqual(self.get()[0]["status"], "mistake")
        self.assertFalse(self.get()[0]["manual"])
        self.assertEqual(self.web.post(URL, json=dict(action="pause", text=ERROR)).status_code, 422)

    def test_clarifying_request_keeps_the_topic_open_across_restart(self):
        self.ask("SR收到乱序帧会立即返回ACK吗？")
        self.ask("我还是没懂，举个例子吧")
        self.ask("那它为什么还能发ACK3？")
        self.ask("我懂了，再讲一下")
        self.store = SQLiteSessionStore(self.db)
        row, = self.get()
        self.assertEqual((row["topic"], row["status"]), ("SR 乱序帧确认", "confused"))
        self.assertEqual((row["questions"], row["confused"], row["mistakes"]), (4, 1, 0))
        self.ask("这一步我明白了")
        self.assertEqual(self.get()[0]["status"], "resolved")

    def test_pause_persistence_and_no_retroactive_collection(self):
        self.ask(FIRST)
        self.assertFalse(self.post("pause")["enabled"])
        self.store = SQLiteSessionStore(self.db)
        self.ask(ERROR)
        self.assertTrue(self.post("resume")["enabled"])
        self.ask("我还是没懂")
        row, = self.get()
        self.assertEqual((row["topic"], row["questions"]), ("GBN 超时重传", 1))
        self.post("pause")
        self.post("resume")
        self.ask("我还是没懂")
        self.assertEqual(len(self.get()), 1)
        self.ask(ERROR)
        self.assertEqual(len(self.get()), 2)

    def test_skip_automation_attachments_and_unrelated_context(self):
        self.store._add_message_sync(self.sid, "user", FIRST)
        self.store._add_message_sync(self.sid, "assistant", FIRST)
        self.ask(ERROR, fields={"cron_job_id": "automated"})
        self.ask(ERROR, fields={"side_chat": True})
        self.ask(ERROR, payload={"mastery_answer": {"question_id": "one"}})
        self.ask("你好", attachments=[{"text": ERROR}])
        self.ask("我还是没懂")
        self.assertEqual(self.get(), [])
        self.ask(FIRST)
        self.ask("我还是没懂", sid=self.store._create_session_sync()["id"])
        self.now += 7200
        self.ask("我还是没懂")
        self.assertEqual(self.get()[0]["questions"], 1)

    def test_workspace_isolation_and_delete(self):
        with self.store._connect() as conn:
            conn.execute("UPDATE sessions SET preferences_json=? WHERE id=?",
                         ('{"workspace_id":"another"}', self.sid))
        self.post("pause")
        mid = self.ask(FIRST)
        self.assertEqual(self.get(), [])
        self.assertEqual(len(profile(self.db, "another")["topics"]), 1)
        self.store._soft_delete_session_sync(self.sid)
        self.assertFalse(profile(self.db, "another")["topics"])
        self.store._hard_delete_session_sync(self.sid)
        with self.store._connect() as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM question_memory WHERE message_id=?", (mid,)).fetchone())

    def test_edit_and_classification_failure(self):
        self.ask(FIRST)
        self.ask("我还是没懂")
        self.ask(ERROR, parent_message_id=None)
        row, = self.get()
        self.assertEqual(row["status"], "mistake")
        with patch("deeptutor.services.practice.question_signals.extract_signal", side_effect=ValueError):
            with self.assertLogs("tests.api.study_legacy", level="WARNING") as logs:
                mid = self.ask(FIRST)
        self.assertNotIn(FIRST, str(logs.output))
        self.assertGreater(mid, row["latest_id"])
        self.assertEqual(self.get(), [row])
