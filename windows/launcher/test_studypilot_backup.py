"""仅用合成原件与临时学习库验证备份，禁止连接网络。"""
from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJECT / ".vscode"), str(PROJECT)]
import studypilot_backup as backup


class SnapshotTest(unittest.TestCase):
    case_number = 0

    def setUp(self):
        # 保留隔离，缩短 Windows 上的 SQLite 与勘误文件测试路径。
        SnapshotTest.case_number += 1
        base = SANDBOX / str(SnapshotTest.case_number)
        self.root = base / "project"
        self.dest = base / "safe"
        self.copy = base / "copy"
        self.data = self.root / backup.APP / "data"
        self.db = self.data / "user/chat_history.db"
        self.db.parent.mkdir(parents=True)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("create table sessions(id text)")

    def test_active_wal_replay_and_filtered_paths(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("insert into sessions values ('committed')")
            db.commit()
            db.execute("insert into sessions values ('pending')")
            paths = [
                "user/workspace/book_learning/book_sample/learning_captures.json",
                "user/workspace/book/book_sample/pages/a.json",
                "user/workspace/reading/123abcde/media/audio.flac",
                "user/workspace/reading/123abcde/raw/lecture.mkv",
                "learning_journal/journal.json", "user/workspace/notebook/1234abcd.json",
                "user/workspace/notebook/notebooks_index.json",
                "knowledge_bases/mock/raw/book.pdf",
                "knowledge_bases/mock/.pdf-corrections/" + "a"*64 + ".json",
                "user/workspace/reading/123abcde/revisions/000001/annotations/r.json",
                "user/workspace/reading/123abcde/positions/r.json",
                "user/workspaces/ws_example/.deeptutor/data/knowledge_bases/demo/raw/paper.pdf",
                "user/workspaces/ws_example/chat/attachments/chat/picture.jpg",
                "user/workspace/chat/attachments/old/a.png",
            ]
            ignored = ["system/user-secrets/key.json", "user/settings/default.yaml", ".env",
                       "user/workspace/book/book_test/assets/deepseek.dpapi",
                       "user/workspace/book/book_test/assets/auth.json",
                       "user/logs/file.txt", "knowledge_bases/mock/raw/.env",
                       "user/workspaces/ws_example/settings/configuration.json",
                       "user/workspace/notebook/credentials.json"]
            for name in paths + ignored:
                p = self.data / name
                p.parent.mkdir(exist_ok=True, parents=True)
                p.write_bytes(b"sample")
            records = backup.create(self.root, self.dest)
            self.assertEqual(len(records), len(paths)+1)
            backup.restore(self.dest, self.copy)
            for name in paths:
                self.assertEqual((self.copy/backup.APP/"data"/name).read_bytes(), b"sample")
            for name in ignored:
                self.assertFalse((self.copy/backup.APP/"data"/name).exists())
            with closing(backup.connect(self.copy/self.db.relative_to(self.root))) as d:
                self.assertEqual(d.execute("SELECT * FROM sessions").fetchall(), [("committed",)])
            db.rollback()

    def test_does_not_overwrite_or_publish_partial_snapshot(self):
        with patch.object(backup, "copy_db", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                backup.create(self.root, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertFalse(list(self.dest.parent.glob(".sp-*")))
        backup.create(self.root, self.dest)
        with self.assertRaises(ValueError):
            backup.create(self.root, self.dest)
        with self.assertRaises(ValueError):
            backup.restore(self.dest, self.root)
        backup.restore(self.dest, self.copy)
        with self.assertRaises(ValueError):
            backup.restore(self.dest, self.copy)

    def test_subject_memory(self):
        base = Path("data/学习记忆") / ("计网_ws_" + "a" * 32)
        (self.root / base).mkdir(parents=True)
        for name in ("memory.json", "知识点.md", "错题.md", "分析笔记.md", "不备份.txt"):
            (self.root / base / name).write_text("档案", encoding="utf8")
        backup.create(self.root, self.dest)
        backup.restore(self.dest, self.copy)
        for name in ("memory.json", "知识点.md", "错题.md", "分析笔记.md"):
            self.assertEqual((self.copy / base / name).read_text("utf8"), "档案")
        self.assertFalse((self.copy / base / "不备份.txt").exists())

    def test_workspace_names_and_file_library(self):
        private = self.data / "user/.runtime"
        private.mkdir()
        bound = self.data / "user/workspaces/ws_example"
        external = self.root / "unmanaged"
        with closing(sqlite3.connect(private / "workspaces.sqlite3")) as db, db:
            db.execute("CREATE TABLE workspaces(id TEXT, payload TEXT)")
            for wid, target in [("ws_example", bound), ("ws_unbound", external)]:
                db.execute("INSERT INTO workspaces VALUES (?,?)", (wid, json.dumps({
                    "path": str(target), "owner_id": "ignored", "display_name": "计网",
                    "study_group": "408", "study_origin": "计算机网络", "study_order": 5,
                })))
        library = bound / ".deeptutor/data/user/workspace/library"
        library.mkdir(parents=True)
        with closing(sqlite3.connect(library / "library.db")) as db, db:
            db.execute("CREATE TABLE library_files(name TEXT)")
            db.execute("INSERT INTO library_files VALUES ('试卷')")
        backup.create(self.root, self.dest)
        backup.restore(self.dest, self.copy)
        labels = json.loads((self.copy / "工作区对照.json").read_bytes())
        self.assertEqual(labels, {"ws_example": {"name": "计网", "archived": False,
                                                   "study_group": "408", "study_origin": "计算机网络",
                                                   "study_order": 5}})
        self.assertFalse((self.copy/private.relative_to(self.root)).exists())
        with closing(backup.connect(self.copy/library.relative_to(self.root)/"library.db")) as db:
            self.assertEqual(db.execute("SELECT * FROM library_files").fetchall(), [("试卷",)])

    def test_invalid_manifest_paths_and_corruption(self):
        recs = backup.create(self.root, self.dest)
        manifest = self.dest/"manifest.json"
        for path in ("../unexpected.txt", "D:/drive.pdf", "/tmp/item", "file:ads",
                     "data/course-os/../../unknown.pdf", "data/course-os/NUL.pdf",
                     backup.APP+"/data/user/settings/secrets.json", recs[0]["path"].upper()):
            bad = dict(recs[0], path=path)
            manifest.write_text(json.dumps(dict(format=backup.FORMAT, files=recs+[bad])), "utf8")
            (self.dest/"manifest.sha256").write_text(backup.digest(manifest),"ascii")
            with self.assertRaises(ValueError):
                backup.restore(self.dest, self.copy)
            self.assertFalse(self.copy.exists())
        manifest.write_text("{}", "utf8")
        with self.assertRaises(ValueError):
            backup.verify(self.dest)

    def test_broken_database_is_rejected(self):
        backup.create(self.root, self.dest)
        (self.dest/"00000000.bin").write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            backup.restore(self.dest, self.copy)
        self.assertFalse(self.copy.exists())

    def test_learning_records_old_question_and_printed_score(self):
        from deeptutor.services.practice import paper_results
        from deeptutor.services.practice.diagnostics import DiagnosticStore
        from deeptutor.services.practice.importing import normalize_question
        from deeptutor.services.practice.papers import PaperStore, example
        from deeptutor.services.practice.storage import PracticeStore, ReviewConflict
        from deeptutor.services.session.sqlite_store import SQLiteSessionStore
        self.db.unlink()  # setUp 只建了一张临时表。这里改用真实的业务建库入口。
        store = SQLiteSessionStore(self.db)
        sid = store._create_session_sync("备份合成练习")["id"]
        from deeptutor.services.practice.question_memory import profile

        mid = store._add_message_sync(sid, "user", "我总是把页号和页内偏移量算错", "chat",
                                      metadata={"turn_id": "offline-test", "request_snapshot": {}})
        # 已完成识别的历史样本，备份测试不应在提交问题时触发模型。
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("INSERT INTO question_memory(message_id,subject,topic,kind) VALUES (?,?,?,?)",
                         (mid, "408", "页号与页内偏移量", "mistake"))
        profile(self.db, "", {"action": "resolve", "subject": "408",
                              "topic": "页号与页内偏移量", "latest_id": mid})
        memory = profile(self.db, "", {"action": "pause"})
        self.assertFalse(memory["enabled"])
        self.assertTrue(memory["topics"][0]["manual"])
        practice = PracticeStore(self.db)
        q = normalize_question({"question":"页面 4 KiB，按字节编址，页内偏移占几位？",
                                "options":{"A":"10", "B":"12"}, "correct_answer":"B", "user_answer":"A"})
        practice.commit_import(practice.stage_import("test.csv","mistakes",[q]))
        papers = PaperStore(self.db)
        paper = papers.save(**example("408", 2027))
        pid = paper["id"]
        receipt = paper_results.record_score(papers, pid, revision=1, attempt_id="test01",
                                             scores=[0]*len(paper["items"]))
        link = paper_results.start_diagnosis(papers, self.db, pid, revision=1, attempt_id="test01",
                                             index=0, lesson="paging")
        before = DiagnosticStore(self.db).view(run_id=link["run_id"])["current"]
        seal = papers.seal(subject="408",year=2020,mode="real",sealed=True)
        backup.create(self.root, self.dest)
        backup.restore(self.dest, self.copy)
        recovered = self.copy/self.db.relative_to(self.root)
        with closing(backup.connect(recovered)) as db:
            self.assertEqual(db.execute("SELECT id FROM sessions").fetchall(), [(sid,)])
            self.assertEqual(db.execute("SELECT question FROM notebook_entries").fetchall(), [(q["question"],)])
        self.assertEqual(profile(recovered, ""), memory)
        book = PaperStore(recovered)
        self.assertEqual(book.detail(pid)["items"], paper["items"])
        with self.assertRaises(ReviewConflict):
            book.detail(seal["id"])
        actual = paper_results.history(book, pid, 1)["records"][0]
        self.assertEqual(receipt["earned"], actual["earned"])
        self.assertEqual(link["run_id"], actual["rows"][0]["run_id"])
        after = DiagnosticStore(recovered).view(run_id=link["run_id"])["current"]
        self.assertEqual(before["question"], after["question"])


def isolate():
    for key in list(os.environ):
        if key.endswith(("_API_KEY", "_BASE_URL", "_PROXY", "_TOKEN")) or key.startswith(
                ("DEEPTUTOR_", "LLM_", "EMBEDDING_", "OPENAI_")):
            os.environ.pop(key)
    for key in ("DEEPTUTOR_HOME", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP"):
        os.environ[key] = str(SANDBOX)
    tempfile.tempdir = str(SANDBOX)
    def guard(event, args):
        if event in ("socket.connect", "socket.sendto", "socket.getaddrinfo", "subprocess.Popen"):
            raise OSError("offline")
    sys.addaudithook(guard)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=PROJECT.parents[1], prefix=".b-") as temp:
        SANDBOX = Path(temp)
        isolate()
        os.chdir(SANDBOX)
        try:
            ok = unittest.main(exit=False, verbosity=2).result.wasSuccessful()
        finally:
            os.chdir(PROJECT)
    sys.exit(0 if ok else 1)
