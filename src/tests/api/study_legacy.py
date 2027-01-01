"""Synthetic pre-existing rows for testing migration, grouping and recall only."""
from contextlib import closing
import json
import logging
import sqlite3
from deeptutor.services.practice.question_memory import _preferences
from deeptutor.services.session.sqlite_store import SQLiteSessionStore as BaseStore
_LOG = logging.getLogger(__name__)


class SQLiteSessionStore(BaseStore):
    def _add_message_sync(self, *args, **kwargs):
        mid = super()._add_message_sync(*args, **kwargs)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("""SELECT session_id,parent_message_id,content,capability,
                              metadata_json,created_at FROM messages WHERE id=? AND role='user'""",
                               (mid,)).fetchone()
            if row:
                capture(conn, mid, *row[:4], json.loads(row[4] or "{}"), row[5])
        if row:
            from deeptutor.services.practice.subject_files import sync
            sync(self.db_path)
        return mid


def _previous(conn, session_id, parent_id, now, after_id, snapshot):
    doc = snapshot.get("kbDocumentScope") or {}
    if (doc.get("selection") or snapshot.get("readingSelection") or snapshot.get("attachments")
            or snapshot.get("readingReferences") or snapshot.get("bookReferences")):
        return None
    # Only the direct user parent or the question directly above its reply.
    # An unrelated turn, branch, quiet interval or a pause breaks inheritance.
    for _ in range(2):
        if not parent_id or parent_id <= after_id:
            return None
        row = conn.execute("""
            SELECT m.role,m.parent_message_id,m.created_at,q.subject,q.topic,q.kind,q.mark
            FROM messages m LEFT JOIN question_memory q ON q.message_id=m.id
            WHERE m.id=? AND m.session_id=?
        """, (parent_id, session_id)).fetchone()
        if row is None or not 0 <= now - row["created_at"] <= 5400:
            return None
        if row["role"] == "assistant":
            parent_id = row["parent_message_id"]
            continue
        if row["role"] == "user" and row["topic"] and row["mark"] not in ("ignored", "test"):
            # Only compare source identifiers. Never classify selections or attached text.
            source = conn.execute("""
                SELECT json_extract(metadata_json,'$.request_snapshot.kbDocumentScope.kb_name'),
                       json_extract(metadata_json,'$.request_snapshot.kbDocumentScope.source_path'),
                       json_extract(metadata_json,'$.request_snapshot.kbDocumentScope.source_hash'),
                       json_extract(metadata_json,'$.request_snapshot.readingMaterialId'),
                       json_extract(metadata_json,'$.request_snapshot.readingMaterialRevision'),
                       json_extract(metadata_json,'$.request_snapshot.knowledgeBases')
                FROM messages WHERE id=?
            """, (parent_id,)).fetchone()
            if tuple(source[:5]) != (
                doc.get("kb_name"), doc.get("source_path"), doc.get("source_hash"),
                snapshot.get("readingMaterialId"), snapshot.get("readingMaterialRevision"),
            ) or json.loads(source[5] or "[]") != (snapshot.get("knowledgeBases") or []):
                return None
            return {key: row[key] for key in ("subject", "topic", "kind")}
        break
    return None


def capture(conn, message_id, session_id, parent_id, text, capability, metadata, now):
    """Called only for new user rows. A failed classifier must not interrupt chat."""
    if not isinstance(metadata, dict) or not metadata.get("turn_id") or metadata.get("cron_job_id"):
        return
    # 新版 DeepSeek 主聊天在回答成功后才写入模型返回的考点。失败时不猜测。
    if metadata.get("study_model"):
        return
    # 主动预习并不表示用户答错或反复困惑。
    if isinstance(text, str) and text.startswith("【初学讲解】"):
        from deeptutor.services.rag.beginner_lesson import parse_lesson
        if parse_lesson(text):
            return
    snapshot = {} if metadata.get("study_deepseek") is True else metadata.get("request_snapshot")
    if not isinstance(snapshot, dict) or metadata.get("side_chat"):
        return
    if capability not in ("", "chat", "reading", "solve", "deep_solve"):
        return
    if any(snapshot.get(k) for k in ("masteryAnswer", "masterySkip", "createTarget", "noteGeneration")):
        return
    try:
        row = conn.execute(
            "SELECT preferences_json FROM sessions WHERE id=? AND deleted_at IS NULL",
            (session_id,),
        ).fetchone()
        if not row:
            return
        workspace = str(json.loads(row[0] or "{}").get("workspace_id") or "")
        enabled, after_id = _preferences(conn, workspace)
        if not enabled:
            return
        from deeptutor.services.practice.question_signals import extract_signal

        previous = (_previous(conn, session_id, parent_id, now, after_id, snapshot)
                    if len(text) <= 100 else None)
        signal = extract_signal(text, previous)
        if workspace:
            from deeptutor.services.practice.subject_files import classify_extra, question_label
            if signal is None:
                signal = classify_extra(text, previous)
        if signal is None:
            return
        conn.execute("""
            INSERT INTO question_memory(message_id,subject,topic,kind)
            VALUES (?,?,?,?) ON CONFLICT(message_id) DO NOTHING
        """, (message_id, signal["subject"], signal["topic"], signal["kind"]))
        if workspace:
            # 只记能否从原消息取题名，候选不额外复制题目。
            label = question_label(text, snapshot, previous, signal)
            conn.execute("INSERT OR IGNORE INTO subject_question(message_id,label) VALUES (?,?)",
                         (message_id, "source" if label else label))
    except Exception:
        _LOG.warning("本次提问未能归入学情档案，聊天正常继续。")
