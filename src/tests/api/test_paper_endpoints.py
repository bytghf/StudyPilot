"""隔离卷库的路由验收。所有题面均为本地原创数据。"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import papers, practice
from deeptutor.services.practice.diagnostics import DiagnosticStore
from deeptutor.services.practice.papers import PaperStore
from deeptutor.services.practice.storage import ReviewConflict
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


ROOT = "/api/question-notebook/practice/papers"


class PaperEndpointsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = SQLiteSessionStore(Path(folder.name) / "w.db")
        self.enterContext(patch.object(papers, "get_sqlite_session_store", lambda: self.store))
        app = FastAPI()
        app.include_router(practice.router, prefix="/api/question-notebook/practice")
        self.web = self.enterContext(TestClient(app))
        self.key = dict(subject="408", year=2025, mode="sample")
        self.sample = self.get("/example?subject=408&year=2025")

    def check(self, result, code):
        self.assertEqual(result.status_code, code, result.text[:256])
        if code == 200:
            self.assertIn("no-store", result.headers["cache-control"])
        return result.json()

    def get(self, path="", code=200):
        return self.check(self.web.get(ROOT + path), code)

    def post(self, path, code=200, **data):
        return self.check(self.web.post(ROOT + path, json=data), code)

    def seal(self, paper, yes=True, code=200):
        fields = {k: paper[k] for k in ("id", "revision", "subject", "year", "mode")}
        return self.post("/seal", code=code, sealed=yes, **fields)

    def test_sealed_year_is_checked_before_parsing_or_reading_items(self):
        year = self.post("/seal", sealed=True, **self.key)
        self.assertTrue(year["sealed"])
        with patch("deeptutor.services.practice.paper_import.preview_paper") as importer:
            r = self.web.post(ROOT + "/preview", params=self.key,
                              files={"file": ("demo.txt", b"1. sample")})
            self.assertEqual(r.status_code, 409)
            importer.assert_not_called()
        self.get("/example?subject=408&year=2025", 409)
        self.post("/save", 409, **self.sample)
        self.get("/" + year["id"], 409)
        self.get("/" + year["id"] + "/print?solutions=true", 409)
        self.post("/save", **{**self.sample, "mode": "real"})
        self.assertEqual(len(self.get()["papers"]), 2)
        open_row = self.seal(year, False)
        self.assertFalse(open_row["sealed"])
        self.assertEqual(self.get("/" + year["id"])["items"], [])
        self.post("/save", **self.sample, id=year["id"], revision=open_row["revision"])

    def test_edit_seal_freshness_and_workspace_boundaries(self):
        saved = self.post("/save", **self.sample)
        key = dict(id=saved["id"], revision=saved["revision"])
        self.post("/save", 409, **self.sample)
        self.post("/save", 409, **{**self.sample, "subject": "math1"}, **key)
        changed = self.post("/save", **{**self.sample, "title": "隔离测试标题"}, **key)
        self.post("/save", 409, **self.sample, **key)
        self.seal(saved, code=409)
        hidden = self.seal(changed)
        row = self.get()["papers"][0]
        self.assertEqual((row["title"], row["structure"], row["count"], row["total"]), ("", "", 0, 0))
        self.assertNotIn("items", row)
        self.get("/" + saved["id"], 409)
        previous = self.store
        self.store = SQLiteSessionStore(previous.db_path.with_name("other.db"))
        self.assertEqual(self.get()["papers"], [])
        self.get("/" + saved["id"], 404)
        self.store = SQLiteSessionStore(previous.db_path)
        self.seal(hidden, False)
        self.assertEqual(self.get("/" + saved["id"])["items"], self.sample["items"])
        with self.store._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0], 0)
            self.assertIsNone(db.execute(
                "SELECT name FROM sqlite_master WHERE name='paper_contents'"
            ).fetchone())

    def test_invalid_scores_and_duplicate_parts_never_create_paper(self):
        item = self.sample["items"][0]
        for rows in ([item, item], [dict(item, points=0.2)], [dict(item, topic="  ")],
                     [dict(item, points=150), dict(item, number="8")], []):
            self.post("/save", 422, **{**self.sample, "items": rows})
        self.assertEqual(self.get()["papers"], [])

    def test_only_one_concurrent_writer_can_save(self):
        store = PaperStore(self.store.db_path)
        row = store.save(**self.sample)

        def edit(n):
            try:
                store.save(**{**self.sample, "title": f"第{n}次修改"},
                           id=row["id"], revision=row["revision"])
                return "saved"
            except ReviewConflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(edit, (1, 2)), ["conflict", "saved"])
        self.assertEqual(store.detail(row["id"])["revision"], row["revision"] + 1)

    def test_sealing_during_preview_invalidates_result(self):
        def during_preview(*args):
            self.post("/seal", **self.key, sealed=True)
            return {"items": [dict(secret="不可返回")], "pages": 1, "warnings": []}

        with patch("deeptutor.services.practice.paper_import.preview_paper", during_preview):
            response = self.web.post(ROOT + "/preview", params=self.key,
                                     files={"file": ("exam.txt", b"1. test")})
            self.assertEqual(response.status_code, 409)
            self.assertNotIn("不可返回", response.text)

    def test_sealing_during_print_blocks_download(self):
        saved = self.post("/save", **self.sample)

        def render(*args, **kw):
            self.seal(saved)
            return b"private content"

        with patch("deeptutor.services.practice.paper_print.render_paper", render):
            result = self.web.get(ROOT + "/" + saved["id"] + "/print")
            self.assertEqual(result.status_code, 409)
            self.assertNotIn(b"private content", result.content)

    def test_preview_does_not_store_until_confirmed(self):
        csv = "题号,题型,分值,章节,考点,题干,答案,解析,页码\n1,选择题,2,通信,窗口,测试,A,核对,3"
        response = self.web.post(ROOT + "/preview", params=self.key,
                                 files={"file": ("exam.csv", csv.encode())})
        data = self.check(response, 200)
        self.assertEqual(data["items"][0]["page"], 3)
        self.assertEqual(self.get()["papers"], [])
        self.post("/save", **{**self.sample, "items": data["items"]})

    def test_marking_disputes_retry_and_diagnosis(self):
        paper = self.post("/save", **self.sample)
        path = "/" + paper["id"]
        action = dict(revision=paper["revision"], attempt_id=uuid4().hex)
        marks = [item["points"] for item in paper["items"]]
        marks[0], marks[1] = 1.5, None
        self.post(path + "/scores", 422, **action, scores=marks[:-1])
        self.post(path + "/scores", 422, **action, scores=[100] + marks[1:])
        score = self.post(path + "/scores", **action, scores=marks)
        self.assertEqual((score["earned"], score["possible"], score["disputed"]), (33.5, 36, 1))
        self.assertEqual(self.post(path + "/scores", **action, scores=marks), score)
        self.post(path + "/scores", 409, **action, scores=[0] + marks[1:])
        self.post(path + "/remedy", 422, **action, index=0, lesson="integral")
        for index in [1, 2, 15]:
            self.post(path + "/remedy", 422, **action, index=index, lesson="paging")
        link = self.post(path + "/remedy", **action, index=0, lesson="paging")
        self.assertEqual(link, self.post(path + "/remedy", **action, index=0, lesson="paging"))
        profile = DiagnosticStore(self.store.db_path).view(run_id=link["run_id"])
        self.assertEqual(len(profile["runs"]), 1)
        self.assertIsNone(profile["entry"])
        self.assertEqual(profile["current"]["source"], "纸笔练习后的自主诊断")
        self.assertEqual(profile["current"]["count"], 0)
        self.store = SQLiteSessionStore(self.store.db_path)
        history = self.get(path + "/scores?revision=1")["records"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["rows"][0]["run_id"], link["run_id"])
        self.seal(paper)
        self.get(path + "/scores?revision=1", 409)
        self.post(path + "/remedy", 409, **action, index=0, lesson="paging")
        self.post(path + "/scores", 409, **action, scores=marks)

    def test_public_outline_respects_reservations_and_cannot_print_as_questions(self):
        key = dict(subject="408", year=2011, mode="real")
        reserved = self.post("/seal", sealed=True, **key)
        with patch("importlib.resources.files") as opening:
            self.get("/public-408?year=2011", 409)
            opening.assert_not_called()
        opened = self.seal(reserved, False)
        draft = self.get("/public-408?year=2011")
        self.assertEqual(len(draft["items"]), 47)
        self.assertTrue(all("非原题" in row["question"] for row in draft["items"]))
        saved = self.post("/save", **draft, id=opened["id"], revision=opened["revision"])
        self.assertEqual(saved["total"], 150)
        self.get("/" + saved["id"] + "/print", 422)
        self.get("/public-408?year=2019", 404)

    def test_standard_template_respects_source_year_seal(self):
        self.post("/seal", subject="408", mode="real", year=2010, sealed=True)
        with patch.object(papers, "compose_fresh") as builder:
            self.post("/compose",409,subject="408",year=2026,focus="full408",basic=40,applied=7)
            builder.assert_not_called()

    def test_print_and_missing_explanations(self):
        paper = self.post("/save", **self.sample)
        path = "/" + paper["id"] + "/print"
        for solutions in ("true", "false"):
            r = self.web.get(ROOT + path, params={"solutions": solutions})
            self.assertEqual(r.status_code, 200, r.content[:96])
            self.assertTrue(r.content.startswith(b"%PDF"))
            self.assertIn("no-store", r.headers["cache-control"])
        self.sample["items"][0]["answer"] = ""
        self.post("/save", **self.sample, id=paper["id"], revision=paper["revision"])
        self.get(path + "?solutions=true", 422)


if __name__ == "__main__":
    unittest.main()
