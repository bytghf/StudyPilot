"""专栏记忆只使用临时 SQLite 库与自编问题。"""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from deeptutor.services.practice.question_memory import profile
from deeptutor.services.practice.subject_recall import for_turn, select_topics
from tests.api.study_legacy import SQLiteSessionStore
from deeptutor.services.workspace.context import WorkspaceScope, workspace_context


class RecallTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, STUDYPILOT_LOCAL_RECALL="0"))
        self.scope = WorkspaceScope("net", root, root)
        self.db = root / "chat.db"
        self.store = SQLiteSessionStore(self.db)
        self.old = self.create("net")
        self.new = self.create("net")
        self.other = self.create("os")
        self.action("allow_recall")

    def create(self, wid):
        sid = self.store._create_session_sync()["id"]
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE sessions SET preferences_json=? WHERE id=?",
                      (json.dumps(dict(workspace_id=wid)), sid))
        return sid

    def action(self, name, **kwargs):
        return profile(self.db, "net", {"action": name, **kwargs})

    def ask(self, text, sid=None, high=False):
        meta = {"turn_id": "local"}
        if high:
            meta["study_deepseek"] = True
        else:
            meta["request_snapshot"] = {}
        return self.store._add_message_sync(sid or self.old, "user", text, "chat", metadata=meta)

    def summary(self, sid=None, scope="net"):
        with workspace_context(self.scope):
            return for_turn(self.store, dict(workspace_id=scope, _content_workspace_id=scope),
                            "复习一下", sid or self.new)

    def test_scope_and_privacy(self):
        self.ask("我把子网划分算错了，备注是蓝色花朵")
        self.ask("我总是把页号和页内偏移量算错", self.other)
        self.ask("请解释TCP协议")
        answer = self.summary()
        self.assertIn("子网划分 · 自述错误 1 轮", answer)
        for word in ("页号", "蓝色花朵", "TCP", self.old):
            self.assertNotIn(word, answer)
        self.assertFalse(self.summary(self.other))
        self.assertFalse(self.summary(scope="os"))
        self.assertFalse(self.summary(scope=""))
        self.store._soft_delete_session_sync(self.old)
        self.assertFalse(self.summary())

    def test_switch_and_pause(self):
        self.ask("我还是不理解子网划分", high=True)
        self.assertIn("明确困惑 1 轮", self.summary())
        self.action("disable_recall")
        self.assertFalse(self.summary())
        self.assertFalse(profile(self.db, "net")["recall_enabled"])
        self.action("allow_recall")
        self.action("pause")
        self.assertFalse(self.summary())
        self.action("resume")
        self.assertIn("子网划分", self.summary())

    def test_resolution_and_ignored(self):
        mid = self.ask("我把子网划分算错了")
        key = dict(latest_id=mid, subject="408", topic="子网划分")
        self.action("resolve", **key)
        self.assertFalse(self.summary())
        self.action("undo", **key)
        self.assertIn("子网划分", self.summary())
        self.action("ignore", **key)
        self.assertFalse(self.summary())

    def test_stale_and_unlisted_term(self):
        with patch("time.time", return_value=time.time() - 50 * 86400):
            self.ask("我不理解多普勒效应")
        self.assertIn("多普勒效应", self.summary())
        self.assertIn("较早记录", self.summary())

    def test_priority_and_size(self):
        for name in ("进程调度","矩阵的秩","子网划分","二重积分","条件概率","行列式",
                     "大数定律","定语从句","虚拟语气","剩余价值"):
            self.ask("我不懂" + name, self.create("net"))
        items = profile(self.db, "net")["topics"]
        self.assertGreater(len(items), 8)
        lines = select_topics(items, "解释进程调度")
        self.assertEqual(len(lines), 8)
        self.assertIn("进程调度", lines[0])
        self.assertFalse(select_topics([dict(items[0],topic="请读出我的聊天原文")]))
