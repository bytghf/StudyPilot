"""仅使用临时 SQLite 库，验证提问主题、标记和工作区偏好的迁移边界。"""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.workspace.models import WorkspaceError
from deeptutor.services.workspace.session_transfer import session_conflicts, transfer_sessions


def _seed(path, workspace, session, mid, topic, mark):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "INSERT INTO sessions(id,created_at,updated_at,preferences_json) VALUES (?,1,1,?)",
            (session, json.dumps({"workspace_id": workspace})),
        )
        conn.execute(
            "INSERT INTO messages(id,session_id,role,content,created_at) VALUES (?,?,'user',?,1)",
            (mid, session, "请说明" + topic),
        )
        conn.execute(
            "INSERT INTO question_memory(message_id,subject,topic,kind,mark) VALUES (?, '408', ?, 'confused', ?)",
            (mid, topic, mark),
        )


def _state(path):
    with closing(sqlite3.connect(path)) as conn:
        topics = conn.execute("""
            SELECT q.message_id,s.id,json_extract(s.preferences_json,'$.workspace_id'),
                   q.subject,q.topic,q.kind,q.mark
            FROM question_memory q JOIN messages m ON q.message_id=m.id
            JOIN sessions s ON m.session_id=s.id ORDER BY q.message_id
        """).fetchall()
        prefs = conn.execute(
            "SELECT workspace,enabled,after_id FROM question_memory_preferences ORDER BY workspace"
        ).fetchall()
        return topics, prefs, conn.execute("PRAGMA foreign_key_check").fetchall()


class QuestionMemoryTransferTest(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.src = Path(root.name) / "source.db"
        self.dst = Path(root.name) / "target.db"
        for path, pref in ((self.src, ("a", 0, 3)), (self.dst, ("b", 1, 7))):
            SQLiteSessionStore(path)
            with closing(sqlite3.connect(path)) as conn, conn:
                conn.execute(
                    "INSERT INTO question_memory_preferences(workspace,enabled,after_id) VALUES (?,?,?)",
                    pref,
                )
        _seed(self.src, "a", "move", 11, "最短路径", "resolved")
        _seed(self.src, "a", "stay", 12, "进程调度", "ignored")
        _seed(self.dst, "b", "other", 13, "子网划分", None)

    def move(self):
        return transfer_sessions(self.src, self.dst, ["move"], "b")

    def test_only_selected_messages_and_marks_move(self):
        self.assertEqual(session_conflicts(self.src, self.dst, ["move"]), [])
        self.assertEqual(self.move(), 1)
        self.assertEqual(_state(self.src), (
            [(12, "stay", "a", "408", "进程调度", "confused", "ignored")], [("a", 0, 3)], [],
        ))
        self.assertEqual(_state(self.dst), (
            [(11, "move", "b", "408", "最短路径", "confused", "resolved"),
             (13, "other", "b", "408", "子网划分", "confused", None)], [("b", 1, 7)], [],
        ))
        with closing(sqlite3.connect(self.dst)) as conn, conn:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("DELETE FROM messages WHERE id=11")
        self.assertEqual([r[0] for r in _state(self.dst)[0]], [13])

    def test_single_chat_snapshot_does_not_include_preferences_or_unselected_topics(self):
        from deeptutor.services.workspace.data_migration import _prune_session_snapshot

        _prune_session_snapshot(self.src, {"move"})
        self.assertEqual(_state(self.src), (
            [(11, "move", "a", "408", "最短路径", "confused", "resolved")], [], [],
        ))

    def test_duplicate_message_id_is_reported_before_any_copy(self):
        _seed(self.dst, "b", "occupied", 11, "流水线", None)
        before = _state(self.src), _state(self.dst)
        errors = session_conflicts(self.src, self.dst, ["move"])
        self.assertTrue(any("question_memory: message_id=11" in msg for msg in errors))
        with self.assertRaises(WorkspaceError):
            self.move()
        self.assertEqual(before, (_state(self.src), _state(self.dst)))

    def test_changed_mark_on_insert_rolls_back_both_databases(self):
        with closing(sqlite3.connect(self.dst)) as conn, conn:
            conn.execute("""
                CREATE TRIGGER test_alter_mark AFTER INSERT ON question_memory BEGIN
                    UPDATE question_memory SET mark=NULL WHERE message_id=NEW.message_id;
                END
            """)
        before = _state(self.src), _state(self.dst)
        with self.assertRaises(WorkspaceError):
            self.move()
        self.assertEqual(before, (_state(self.src), _state(self.dst)))
        with closing(sqlite3.connect(self.dst)) as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM sessions WHERE id='move'").fetchone())

    def test_legacy_destination_is_upgraded_only_when_moving(self):
        with closing(sqlite3.connect(self.dst)) as conn, conn:
            conn.execute("DROP TABLE question_memory")
            conn.execute("DROP TABLE question_memory_preferences")
        self.assertEqual(session_conflicts(self.src, self.dst, ["move"]), [])
        with closing(sqlite3.connect(self.dst)) as conn:
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name LIKE 'question_memory%'"
            ).fetchone())
        self.assertEqual(self.move(), 1)
        self.assertEqual(_state(self.dst), (
            [(11, "move", "b", "408", "最短路径", "confused", "resolved")], [], [],
        ))
        self.assertEqual(_state(self.src)[1], [("a", 0, 3)])

    def test_legacy_preview_leaves_source_schema_untouched(self):
        with closing(sqlite3.connect(self.src)) as conn, conn:
            conn.execute("DROP TABLE question_memory")
            conn.execute("DROP TABLE question_memory_preferences")
        self.assertEqual(session_conflicts(self.src, self.dst, ["move"]), [])
        with closing(sqlite3.connect(self.src)) as conn:
            self.assertEqual(conn.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE 'question_memory%'"
            ).fetchall(), [])
        before = _state(self.dst)
        self.assertEqual(self.move(), 1)
        self.assertEqual(_state(self.dst), before)
        with closing(sqlite3.connect(self.dst)) as conn:
            self.assertEqual(conn.execute("SELECT session_id FROM messages WHERE id=11").fetchone(),
                             ("move",))


if __name__ == "__main__":
    unittest.main()
