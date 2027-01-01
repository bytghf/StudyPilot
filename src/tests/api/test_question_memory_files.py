"""科目档案在独立目录测试，不接触正式学习记录或模型。"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from deeptutor.services.practice import subject_files as files
from deeptutor.services.practice.question_memory import profile
from deeptutor.services.practice.subject_recall import for_turn
from tests.api.study_legacy import SQLiteSessionStore
from deeptutor.services.workspace.context import WorkspaceScope, workspace_context


class SubjectFilesTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        app = root / "study"
        self.enterContext(patch.object(files, "_APP", app))
        self.wid = "ws_" + uuid4().hex
        self.folder = root / "data/学习记忆" / ("计网_" + self.wid)
        user = app / "data/user"
        self.home = user / "workspaces" / self.wid
        self.db = self.home / ".deeptutor/data/user/chat_history.db"
        self.db.parent.mkdir(parents=True)
        (user / ".runtime").mkdir()
        with closing(sqlite3.connect(user / ".runtime/workspaces.sqlite3")) as c, c:
            c.execute("CREATE TABLE workspaces(id TEXT,payload TEXT)")
            c.execute("INSERT INTO workspaces VALUES (?,?)", (self.wid, json.dumps(dict(
                path=str(self.home), study_group="408", display_name="计网", kind="workspace"))))
        self.store = SQLiteSessionStore(self.db)
        self.sid = self.session()
        self.target = self.session()
        self.action("allow_recall")

    def session(self):
        sid = self.store._create_session_sync()["id"]
        self.store._update_session_preferences_sync(sid, {"workspace_id": self.wid})
        return sid

    def ask(self, text, sid=None, legacy=False):
        sid = sid or self.sid
        meta = dict(turn_id=uuid4().hex)
        meta.update({"study_deepseek": True} if legacy else {"request_snapshot": {}})
        mid = self.store._add_message_sync(sid, "user", text, "chat", metadata=meta)
        self.store._add_message_sync(sid, "assistant", "演示回答", "chat", parent_message_id=mid)
        return mid

    def action(self, action, **kwargs):
        return profile(self.db, self.wid, dict(action=action, **kwargs))

    def recall(self, other=False):
        wid = self.wid
        with workspace_context(WorkspaceScope(wid, self.home.parent, self.home)):
            return for_turn(self.store, dict(workspace_id="wrong" if other else wid,
                                             _content_workspace_id=wid), "哪些需要关注？", self.target)

    def data(self):
        return json.loads((self.folder / "memory.json").read_text("utf8"))

    def test_first_question_then_deep(self):
        self.ask("我不懂子网划分")
        self.assertFalse(self.recall())
        self.assertNotIn("子网划分", str(self.data()))
        self.assertEqual([], profile(self.db, self.wid)["topics"])
        self.ask("那如果再借一位呢？")
        self.assertFalse(self.recall())
        self.ask("为什么还需要减二？", legacy=True)
        item, = self.data()["topics"]
        self.assertEqual((item["questions"], item["total_rounds"], item["reason"]), (3, 1, "连续追问"))
        self.assertIn("子网划分", self.recall())
        self.assertFalse(self.recall(other=True))
        self.assertNotIn("减二", self.recall())
        self.assertEqual(item["total_errors"], 0)

    def test_new_topic_and_neutral_interest(self):
        self.ask("什么是范畴对偶？")
        self.ask("解释一下范畴对偶", self.session())
        item, = self.data()["topics"]
        self.assertEqual((item["topic"], item["total_rounds"]), ("范畴对偶", 2))
        self.assertEqual(item["total_errors"], 0)
        self.assertIn("累计提问 2 次", self.recall())
        self.assertNotIn("范畴对偶", (self.folder / "错题.md").read_text("utf8"))

    def test_repeat_errors_restart_and_different_numbers(self):
        self.ask("我总是把子网划分第12题算错")
        self.ask("我又算错了")
        self.assertFalse(self.recall())
        self.ask("我又把子网划分第12题算错了", self.session(), legacy=True)
        self.store = SQLiteSessionStore(self.db)
        self.ask("我把子网划分第13题算错了", self.session())
        self.assertEqual([q["errors"] for q in self.data()["questions"]], [2, 1])
        self.assertIn("常错", (self.folder / "错题.md").read_text("utf8"))
        self.assertNotIn("12题", self.recall())
        note = self.folder / "分析笔记.md"
        note.write_text("PRIVATE", encoding="utf8")
        before = self.data()
        files.sync(self.db)
        self.assertEqual(before, self.data())
        self.assertEqual(note.read_text("utf8"), "PRIVATE")
        self.assertNotIn("PRIVATE", self.recall())
        with patch.object(files, "sync", side_effect=AssertionError("没有变化，直接读档")):
            self.assertIn("子网划分", self.recall())

    def test_ignored_resolved_deleted_and_restore(self):
        self.ask("我把子网划分第12题算错了")
        sid = self.session()
        mid = self.ask("我不理解子网划分", sid)
        key = dict(subject="408", topic="子网划分", latest_id=mid)
        self.action("resolve", **key)
        self.assertFalse(self.recall())
        self.assertEqual(self.data()["topics"][0]["status"], "resolved")
        self.action("undo", **key)
        self.assertIn("子网划分", self.recall())
        self.action("ignore", **key)
        self.assertFalse(self.recall())
        self.action("undo", **key)
        self.store._soft_delete_session_sync(sid)
        self.assertFalse(self.data()["topics"])
        self.store._restore_session_sync(sid)
        self.assertIn("子网划分", self.recall())
        self.store._update_session_preferences_sync(sid, {"archived": True})
        self.assertFalse(self.data()["topics"])

    def test_pause_private_and_other_topics(self):
        self.ask("我不懂子网划分")
        self.action("pause")
        self.ask("我不懂子网划分", self.session())
        self.action("resume")
        self.ask("我不懂页内偏移量", self.session())
        self.ask("我不懂子网划分，密码是ABC123", self.session())
        self.assertEqual(self.data()["topics"], [])
        self.assertFalse(self.recall())
        self.ask("子网划分怎么计算？", self.session())
        self.action("disable_recall")
        self.assertFalse(self.recall())
        self.assertNotIn("密码", str(self.data()))
        self.assertEqual(self.data()["topics"][0]["questions"], 2)

    def test_mismatched_memory_never_overwritten(self):
        file = self.folder / "memory.json"
        file.write_text('{"workspace":"wrong","schema":1}', encoding="utf8")
        with self.assertLogs(files._LOG, level="WARNING"):
            self.ask("我不懂子网划分")
        self.assertEqual(self.data()["workspace"], "wrong")
