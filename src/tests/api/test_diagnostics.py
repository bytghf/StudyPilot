"""从原错题到隔日新题。只使用本机临时数据库和受控服务端时钟。"""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import practice, question_notebook
from deeptutor.services.practice.diagnostics import DiagnosticStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


PREFIX = "/api/question-notebook"
URL = PREFIX + "/practice/diagnosis"


class DiagnosisTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "records.db"
        self.store = SQLiteSessionStore(self.db)
        self.now = 1798500000.0
        self.sid = self.store._create_session_sync("原创练习")["id"]
        app = FastAPI()
        for module, prefix in ((practice, PREFIX + "/practice"), (question_notebook, PREFIX)):
            self.enterContext(patch.object(module, "get_sqlite_session_store", lambda: self.store))
            app.include_router(module.router, prefix=prefix)
        self.enterContext(patch.object(
            practice, "DiagnosticStore", lambda path: DiagnosticStore(path, clock=lambda: self.now)
        ))
        self.web = self.enterContext(TestClient(app))
        response = self.web.post(PREFIX + "/entries/upsert", json={
            "session_id": self.sid, "turn_id": "test", "question_id": "q1",
            "question": "二级页表寻址，按字节编址，页大小为 4 KiB，页内偏移占几位？",
            "user_answer": "10", "correct_answer": "12", "is_correct": False,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.entry = response.json()["id"]

    def get(self, code=200, **params):
        r = self.web.get(URL, params=params)
        self.assertEqual(r.status_code, code, r.text)
        if code == 200:
            self.assertIn("no-store", r.headers["cache-control"])
        return r.json()

    def post(self, action, run=None, code=200, **kw):
        body = dict(action=action, request_id=uuid4().hex)
        if run:
            body.update(run_id=run["run_id"], revision=run["revision"])
        r = self.web.post(URL, json={**body, **kw})
        self.assertEqual(r.status_code, code, r.text)
        if code == 200:
            self.assertIn("no-store", r.headers["cache-control"])
            return r.json()["current"]

    def start(self, **kw):
        return self.post("start", **{"lesson": "paging", "entry_id": self.entry, **kw})

    def key(self, run):
        with DiagnosticStore(self.db).practice.connect() as db:
            state = db.execute("SELECT state_json FROM diagnostic_runs WHERE run_id=?",
                               (run["run_id"],)).fetchone()[0]
        return json.loads(state)["pending"]["answer"]

    def answer(self, run, **kw):
        self.now += 7
        key = self.key(run)
        return self.post("answer", run, **{"answer": key, "independent": True, **kw})

    def test_only_offset_needs_remediation_then_new_retest_after_restart(self):
        view = self.get(entry_id=self.entry)
        self.assertEqual(view["entry"]["recommended"], "paging")
        self.assertTrue(all(s["status"] == "未评估" for s in view["lessons"][0]["stats"].values()))
        run = self.start(reason="是否读错了二进制位数？")
        self.assertEqual(run["weak"], [])
        self.assertEqual(set(run["question"]), {"prompt", "format", "stage", "skill", "hint"})
        self.assertIsNone(run["question"]["hint"])
        self.assertEqual(run["question"]["skill"], "offset")
        run = self.answer(run, answer="0")
        for skill in ("index", "frame"):
            self.assertEqual(run["question"]["skill"], skill)
            run = self.answer(run)
        self.assertEqual(run["weak"], ["offset"])
        self.assertEqual((run["stage"], run["question"]["skill"]), ("drill", "offset"))
        self.assertNotEqual(run["question"]["prompt"], run["attempts"][0]["prompt"])
        run = self.answer(run)
        self.assertEqual((run["stage"], run["weak"]), ("variant", []))
        run = self.answer(run)
        self.assertEqual((run["stage"], run["due_at"]), ("waiting", self.now + 86400))
        self.assertIsNone(run["question"])
        run = self.post("note", run, note="KiB 需要先换算为字节")
        self.store = SQLiteSessionStore(self.db)
        self.now = run["due_at"] - 1
        restored = self.get(run_id=run["run_id"])["current"]
        self.assertEqual(restored, run)
        self.post("hint", run, code=409)
        self.post("answer", run, answer="1", independent=True, code=409)
        self.now += 1
        after = self.get(run_id=run["run_id"])["current"]
        self.assertEqual(after["stage"], "retest")
        self.assertNotIn(after["question"]["prompt"], [a["prompt"] for a in run["attempts"]])
        done = self.answer(after)
        self.assertEqual((done["stage"], done["count"]), ("done", 6))
        self.assertEqual(done["attempts"][-1]["response_time"], 7)
        self.assertEqual(done["attempts"][-1]["due_at"], run["due_at"])
        self.store = SQLiteSessionStore(self.db)
        self.assertEqual(self.get(run_id=run["run_id"])["current"], done)
        self.assertEqual(self.get()["lessons"][0]["stats"]["apply"]["status"], "复测通过")
        self.post("answer", done, code=409, independent=True, answer="0")

    def test_hint_and_external_help_do_not_prove_mastery(self):
        run = self.post("hint", self.start())
        self.assertTrue(run["question"]["hint"])
        run = self.answer(run)
        self.assertFalse(run["attempts"][0]["independent"])
        self.assertEqual(run["attempts"][0]["hints_used"], 1)
        run = self.answer(run, independent=False)
        run = self.answer(run)
        self.assertEqual((run["stage"], run["weak"]), ("drill", []))
        self.assertEqual(self.get()["lessons"][0]["stats"]["offset"]["status"], "待独立验证")
        run = self.answer(run, independent=False)
        self.assertEqual(run["question"]["skill"], "offset")
        run = self.answer(run)
        self.assertEqual(run["question"]["skill"], "index")
        run = self.answer(run)
        self.assertEqual(run["stage"], "variant")
        run = self.answer(self.post("hint", run))
        self.assertEqual((run["stage"], run["due_at"]), ("drill", None))
        self.assertEqual(run["question"]["skill"], "apply")

    def test_independent_basics_and_failed_retest(self):
        run = self.start()
        for _ in range(3):
            run = self.answer(run)
        self.assertIn("审题", run["summary"])
        self.assertEqual(run["stage"], "variant")
        run = self.answer(run)
        self.now = run["due_at"]
        run = self.get(run_id=run["run_id"])["current"]
        run = self.answer(run, answer=str(int(self.key(run)) + 1))
        self.assertEqual((run["stage"], run["weak"]), ("drill", ["apply"]))
        run = self.answer(run)
        self.assertEqual(run["stage"], "variant")
        run = self.answer(run)
        self.assertEqual(run["due_at"], self.now + 86400)

    def test_repeat_submission_stale_clients_invalid_format(self):
        run = self.start(request_id="start")
        self.assertEqual(run, self.start(request_id="start"))
        self.post("start", request_id="start", lesson="arq", code=409)
        self.post("answer", run, answer="!", independent=True, code=422)
        self.post("answer", run, answer="10", independent=True, due_at=1, code=422)
        self.post("answer", run, answer="10", code=422)
        self.assertEqual(self.get(run_id=run["run_id"])["current"], run)
        body = dict(request_id="same", answer=self.key(run), independent=True)
        accepted = self.post("answer", run, **body)
        self.assertEqual(accepted, self.post("answer", run, **body))
        self.post("hint", run, code=409)
        self.post("answer", run, code=409, **{**body, "answer": "0"})
        self.assertEqual(self.get(run_id=run["run_id"])["current"]["count"], 1)

    def test_prerequisites_persist_and_reject_cycles_and_stale_changes(self):
        edges = self.get()["lessons"][0]["edges"]
        for invalid in ([["index", "offset"], ["offset", "index"]], [["offset", "offset"]],
                        [["frame", "space"]], [["apply", "index"]], edges + edges):
            self.post("edges", lesson="paging", previous_edges=edges, edges=invalid, code=422)
        self.assertEqual(self.get()["lessons"][0]["edges"], edges)
        old_run = self.start()
        self.post("edges", lesson="paging", previous_edges=edges, edges=[["index", "offset"]])
        self.post("edges", lesson="paging", previous_edges=edges, edges=[], code=409)
        self.store = SQLiteSessionStore(self.db)
        self.assertEqual(self.start()["question"]["skill"], "index")
        self.assertEqual(self.get(run_id=old_run["run_id"])["current"], old_run)
        self.post("edges", lesson="paging", previous_edges=[["index", "offset"]], edges=[])
        self.store = SQLiteSessionStore(self.db)
        self.assertEqual(self.get()["lessons"][0]["edges"], [])

    def test_disputed_results_are_retained_without_affecting_statistics(self):
        run = self.answer(self.start(), answer="0")
        self.assertEqual(self.get()["lessons"][0]["stats"]["offset"]["status"], "需补练")
        run = self.post("dispute", run)
        self.assertEqual((run["stage"], run["count"], run["question"]), ("disputed", 1, None))
        self.assertEqual(self.get()["lessons"][0]["stats"]["offset"]["status"], "未评估")
        self.post("answer", run, independent=True, answer="12", code=409)

    def test_archived_or_voided_origin_and_workspace_isolation(self):
        run = self.answer(self.start())
        standalone = self.post("start", lesson="integral")
        other = SQLiteSessionStore(self.db.with_name("other.db"))
        self.assertEqual(DiagnosticStore(other.db_path).view()["runs"], [])
        with DiagnosticStore(self.db).practice.connect() as db:
            db.execute("UPDATE sessions SET deleted_at=? WHERE id=?", (self.now, self.sid))
        self.get(run_id=run["run_id"], code=404)
        self.assertEqual([r["run_id"] for r in self.get()["runs"]], [standalone["run_id"]])
        with DiagnosticStore(self.db).practice.connect() as db:
            db.execute("UPDATE sessions SET deleted_at=NULL WHERE id=?", (self.sid,))
        self.assertEqual(len(self.get()["runs"]), 2)
        with DiagnosticStore(self.db).practice.connect() as db:
            db.execute("UPDATE notebook_entries SET result='voided' WHERE id=?", (self.entry,))
        self.get(entry_id=self.entry, code=404)
        self.post("hint", run, code=404)
        self.assertEqual(self.get()["lessons"][0]["stats"]["offset"]["independent"], 0)
        with DiagnosticStore(self.db).practice.connect() as db:
            db.execute("DELETE FROM notebook_entries WHERE id=?", (self.entry,))
            self.assertIsNone(db.execute(
                "SELECT 1 FROM diagnostic_runs WHERE run_id=?", (run["run_id"],)
            ).fetchone())

    def test_reanswer_does_not_rewrite_diagnosis_origin(self):
        run = self.start()
        origin = self.get(run_id=run["run_id"])["entry"]
        with DiagnosticStore(self.db).practice.connect() as db:
            db.execute(
                "UPDATE notebook_entries SET user_answer=?,result='correct' WHERE id=?",
                ("12", self.entry),
            )
        self.assertEqual(self.get(entry_id=self.entry)["entry"]["user_answer"], "12")
        self.assertEqual(self.get(run_id=run["run_id"])["entry"], origin)

    def test_independent_subjects(self):
        for topic in ("integral", "arq"):
            run = self.post("start", lesson=topic, reason="自主检查")
            for _ in range(4):
                run = self.answer(run)
            self.assertEqual(run["stage"], "waiting")
            self.now = run["due_at"]
            run = self.answer(self.get(run_id=run["run_id"])["current"])
            self.assertEqual(run["stage"], "done")
        statuses = {lesson["id"]: lesson["stats"]["apply"]["status"]
                    for lesson in self.get()["lessons"]}
        self.assertEqual(statuses, {"integral": "复测通过", "arq": "复测通过", "paging": "未评估"})


if __name__ == "__main__":
    unittest.main()
