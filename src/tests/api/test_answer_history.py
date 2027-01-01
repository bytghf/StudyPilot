"""普通重答、整卷摘要和旧题升级。仅使用临时库与原创题。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import question_notebook, sessions
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

URL = "/api/question-notebook/entries"


class AnswerHistoryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "records.db"
        self.store = SQLiteSessionStore(self.db)
        self.sid = self.store._create_session_sync("原创练习")["id"]
        app = FastAPI()
        for module, prefix in ((question_notebook, "/api/question-notebook"),
                               (sessions, "/api/sessions")):
            self.enterContext(patch.object(module, "get_sqlite_session_store", lambda: self.store))
            app.include_router(module.router, prefix=prefix)
        self.web = self.enterContext(TestClient(app))
        self.base = dict(
            session_id=self.sid, turn_id="t1", question_id="1",
            question="32 位虚拟地址，4 KiB 页，页内偏移有几位？", correct_answer="12",
            user_answer="10", is_correct=False,
        )

    def submit(self, code=200, **kwargs):
        response = self.web.post(URL + "/upsert", json={**self.base, **kwargs})
        self.assertEqual(response.status_code, code, response.text)
        if code == 200:
            self.entry = response.json()["id"]
            self.path = f"{URL}/{self.entry}"
        return response.json()

    def history(self, **params):
        response = self.web.get(self.path + "/history", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("no-store", response.headers["cache-control"])
        return response.json()

    def test_legacy_client_and_summary(self):
        self.submit()
        self.submit(user_answer="12", is_correct=True)
        for report_only in (False, True):
            res = self.web.post(f"/api/sessions/{self.sid}/quiz-results", json={
                "answers": [{**self.base, "user_answer": "12", "is_correct": True}],
                "turn_id": "t1", "report_only": report_only,
            })
            self.assertEqual(res.status_code, 200, res.text)
            self.assertEqual(res.json()["notebook_count"], 0 if report_only else 1)
        self.assertEqual(self.history()["total"], 2)
        first = self.history(limit=1, offset=1)["items"][0]
        self.assertEqual(first["user_answer"], "10")
        self.assertIsNone(first["independent"])
        self.assertIsNone(first["hints_used"])
        self.assertNotIn("correct_answer", first)
        self.assertEqual(self.history(limit=1)["items"][0]["result"], "correct")
        self.assertEqual(self.web.get(self.path + "/history?limit=101").status_code, 422)
        self.assertEqual(self.web.get(self.path + "/history?offset=-1").status_code, 422)

    def test_retry_reanswer_and_late_judgment(self):
        self.submit(request_id="one", independent=True, response_time=18)
        self.submit(request_id="one", independent=True, response_time=18)
        self.assertEqual(self.history()["total"], 1)
        self.submit(request_id="one", user_answer="13", code=409)
        self.submit(request_id="two", independent=False, hints_used=1)
        self.assertEqual(self.history()["total"], 2)
        self.submit(request_id="one", independent=True, response_time=18, code=409)
        self.assertEqual(self.web.get(self.path).json()["request_id"], "two")
        for key, code in (("one", 409), ("two", 200)):
            res = self.web.patch(self.path, json={"request_id": key, "result": "partial"})
            self.assertEqual(res.status_code, code, res.text)
        self.web.patch(self.path, json={"bookmarked": True})
        latest, earlier = self.history()["items"]
        self.assertEqual((latest["result"], earlier["result"]), ("partial", "incorrect"))
        self.assertIs(latest["independent"], False)
        self.assertEqual(latest["hints_used"], 1)
        self.assertIs(earlier["independent"], True)
        self.assertEqual(earlier["response_time"], 18)
        self.assertNotEqual(latest["history_id"], earlier["history_id"])

    def test_missing_judge_token_and_conflicting_retry(self):
        self.submit(request_id="a", independent=True)
        self.submit(request_id="a", independent=False, code=409)
        self.submit(request_id="b", independent=True, hints_used=1, code=422)
        self.submit(request_id="b", user_answer="", code=422)
        self.submit(request_id="b", user_answer_images=[{"filename": "x.png"}], code=422)
        self.assertEqual(self.web.patch(self.path, json={"ai_judgment": "旧判定"}).status_code, 409)
        self.assertEqual(self.web.patch(self.path, json={
            "request_id": "a", "ai_judgment": "先写偏移量", "result": "partial",
        }).status_code, 200)
        again = self.submit(request_id="b")
        self.assertFalse(again.get("ai_judgment"))
        self.assertEqual([i["result"] for i in self.history()["items"]], ["incorrect", "partial"])

    def test_versions_restart_and_cleanup(self):
        self.submit(request_id="a")
        first = self.entry
        self.submit(request_id="b", question="改为 8 KiB 页，偏移几位？", correct_answer="13")
        self.store = SQLiteSessionStore(self.db)
        self.assertEqual([x["question"] for x in self.history()["items"]],
                         ["改为 8 KiB 页，偏移几位？", self.base["question"]])
        self.submit(turn_id="t2", request_id="a")
        self.assertNotEqual(self.entry, first)
        self.assertEqual(self.history()["total"], 1)
        self.assertEqual(self.web.delete(self.path).status_code, 200)
        self.assertEqual(self.web.get(self.path + "/history").status_code, 404)
        with self.store._connect() as conn:
            ids = conn.execute("SELECT DISTINCT entry_id FROM notebook_answer_history")
            self.assertEqual([row[0] for row in ids], [first])
            self.assertEqual(conn.execute("SELECT count(*) FROM assessment_attempts").fetchone()[0], 0)
        self.store._soft_delete_session_sync(self.sid)
        self.assertEqual(self.web.get(f"{URL}/{first}/history").status_code, 404)

    def test_upgrade_does_not_invent_attempts(self):
        self.submit(question_id="empty", user_answer="")
        empty = self.path
        self.assertEqual(self.history()["total"], 0)
        self.submit(attempt_count=9)
        with self.store._connect() as conn:
            conn.execute("DROP TABLE notebook_answer_history")
        for _ in range(2):
            self.store = SQLiteSessionStore(self.db)
            self.assertEqual(self.web.get(empty + "/history").json()["total"], 0)
            self.assertEqual(self.history()["total"], 1)
            self.assertTrue(self.history()["items"][0]["legacy"])
        self.submit(request_id="next", user_answer="12", is_correct=True)
        self.assertEqual(self.history()["total"], 2)

    def test_upgrade_keeps_book_answer_without_session(self):
        origin = dict(
            session_id="", origin_type="document_analysis", origin_ref="book:paging",
            source="book", turn_id="", question_id="offset",
        )
        self.submit(**origin, attempt_count=7, user_answer="10")
        with self.store._connect() as conn:
            conn.execute("DROP TABLE notebook_answer_history")
        for _ in range(2):
            self.store = SQLiteSessionStore(self.db)
            before = self.history()
            self.assertEqual(before["total"], 1)
            old = before["items"][0]
            self.assertTrue(old["legacy"])
            self.assertEqual(old["user_answer"], "10")
            self.assertIsNone(old["independent"])
        saved = self.submit(
            **origin, request_id="new-offset", user_answer="12",
            is_correct=True, independent=False,
        )
        self.assertIs(saved["independent"], False)
        self.store = SQLiteSessionStore(self.db)
        latest, previous = self.history()["items"]
        self.assertEqual(previous, old)
        self.assertFalse(latest["legacy"])
        self.assertEqual(latest["user_answer"], "12")
        self.assertIs(latest["independent"], False)

    def test_independence_is_restored_for_current_submission_only(self):
        lookup = {key: self.base[key] for key in ("session_id", "question_id", "turn_id")}
        for key, mode in (("solo", True), ("help", False), ("unknown", None)):
            with self.subTest(key=key):
                flags = {} if mode is None else {"independent": mode}
                saved = self.submit(request_id=key, **flags)
                self.assertIs(saved["independent"], mode)
                self.store = SQLiteSessionStore(self.db)
                for response in (
                    self.web.get(self.path),
                    self.web.get(URL + "/lookup/by-question", params=lookup),
                ):
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(response.json()["request_id"], key)
                    self.assertIs(response.json()["independent"], mode)
        self.assertEqual(
            [item["independent"] for item in self.history()["items"]],
            [None, False, True],
        )

    def test_picture_retry_does_not_replace_an_attachment(self):
        from unittest.mock import AsyncMock

        uploads = AsyncMock()
        uploads.put.return_value = "/stored/answer.png"
        picture = {"id": "client", "base64": "QUJD", "filename": "answer.png"}
        with patch.object(question_notebook, "get_attachment_store", return_value=uploads):
            args = dict(request_id="upload-1", user_answer_images=[picture], result="ungraded")
            first = self.submit(**args)
            attachment_id = first["user_answer_images"][0]["id"]
            self.assertNotEqual(attachment_id, "client")
            self.assertEqual(self.submit(**args)["id"], first["id"])
            changed = {**picture, "base64": "REVG", "id": attachment_id}
            self.submit(**{**args, "user_answer_images": [changed]}, code=409)
            uploads.put.assert_awaited_once()
            self.assertEqual(uploads.put.await_args.kwargs["data"], b"ABC")
            uploads.delete_attachment.assert_not_awaited()
            self.assertEqual(self.history()["total"], 1)
            self.assertNotIn("_image_signature", self.history()["items"][0])
            self.submit(**{**args, "request_id": "upload-2", "user_answer_images": [changed]})
            self.assertNotEqual(uploads.put.await_args.kwargs["attachment_id"], attachment_id)
            self.assertEqual(self.history()["total"], 2)

    def test_voided_excluded_from_mistakes_but_history_remains(self):
        self.submit(request_id="bad")
        self.assertEqual(self.web.get(URL, params={"mistakes_only": "true"}).json()["total"], 1)
        with self.store._connect() as conn:
            conn.execute("UPDATE notebook_entries SET result='voided' WHERE id=?", (self.entry,))
            conn.execute("UPDATE practice_review_state SET is_mistake=1 WHERE entry_id=?", (self.entry,))
        listing = self.web.get(URL, params={"mistakes_only": "true"})
        self.assertEqual(listing.json()["total"], 0)
        self.assertFalse(self.web.get(self.path).json().get("practice"))
        self.assertEqual(self.history()["total"], 1)

    def test_transaction_rollback_and_image_counts(self):
        self.submit(request_id="pic", user_answer="", result="ungraded",
                    user_answer_images=[{"id": "pic", "url": "/example.png"}])
        item = self.history()["items"][0]
        self.assertEqual(item["image_count"], 1)
        self.assertNotIn("example.png", str(item))
        with self.assertRaises(ValueError):
            self.store._upsert_notebook_entries_sync(self.sid, [
                {**self.base, "user_answer": "12", "request_id": "second"},
                {**self.base, "origin_ref": "other"},
            ])
        self.assertEqual(self.history()["total"], 1)
        self.assertEqual(self.web.get(self.path).json()["request_id"], "pic")
