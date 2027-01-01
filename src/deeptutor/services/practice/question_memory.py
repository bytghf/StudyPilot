"""Only short, local evidence tied to a live learner message. Never a second chat log."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import sqlite3
import time

from .storage import PracticeStore, ReviewConflict

_SHANGHAI = timezone(timedelta(hours=8))
_LOG = logging.getLogger(__name__)


def initialize(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS subject_question (
            message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            label TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS subject_recall (
            workspace TEXT PRIMARY KEY, enabled INTEGER NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS question_memory (
            message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            subject TEXT NOT NULL, topic TEXT NOT NULL,
            kind TEXT NOT NULL, mark TEXT DEFAULT NULL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS question_memory_topic
        ON question_memory(subject, topic, message_id)
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS question_memory_preferences (
            workspace TEXT PRIMARY KEY, enabled INTEGER NOT NULL, after_id INTEGER NOT NULL
        )
    """)


def _preferences(conn, workspace):
    row = conn.execute(
        "SELECT enabled, after_id FROM question_memory_preferences WHERE workspace=?",
        (workspace,),
    ).fetchone()
    return (bool(row[0]), row[1]) if row else (True, 0)


def _rounds(rows):
    """同一对话链相邻的追问只记一轮，保留这一轮最明确的信号。"""
    levels = {"question": 0, "confused": 1, "mistake": 2}
    rounds = []
    newer = None
    for row in rows:
        if (newer is None or newer["prior_id"] != row["message_id"]
                or newer["created_at"] - row["created_at"] > 5400):
            rounds.append(row)
        elif levels[row["kind"]] > levels[rounds[-1]["kind"]]:
            rounds[-1] = row
        newer = row
    return rounds


def _summarize(rows, now):
    """按最近 30 天和最近一次处理分界。超期不推断掌握，也不再优先组卷。"""
    latest = rows[0]
    cutoff = now - 30 * 86400
    active = []
    for row in rows:
        if row["mark"] or row["kind"] == "resolved":
            break
        active.append(row)
    valid = [r for r in rows if r["kind"] != "resolved"]

    def day(row):
        return datetime.fromtimestamp(row["created_at"], _SHANGHAI).date()

    # 保留较早时的判断供查阅。新提问不会带回已过期的错误。
    stale = latest["created_at"] < cutoff
    start = min(now, latest["created_at"]) - 30 * 86400 if stale else cutoff
    current = _rounds([row for row in active if row["created_at"] >= start])
    errors = sum(r["kind"] == "mistake" for r in current)
    doubts = sum(r["kind"] == "confused" for r in current)
    if latest["mark"]:
        status = latest["mark"]
    elif not current:
        status = "resolved"
    elif errors:
        status = "mistake"
    elif len({day(r) for r in current}) > 1 or doubts > 1:
        status = "repeated"
    elif doubts:
        status = "confused"
    else:
        status = "observed"

    # 仅明确困惑或自述错误在处理后再现时提示。忽略过的主题不作为复现依据。
    returned = False
    if errors or doubts:
        for prior in rows[len(active):]:
            if prior["mark"] == "ignored":
                break
            if prior["kind"] in ("mistake", "confused"):
                returned = True
                break
    priority = 0
    if not stale and status in ("mistake", "repeated", "confused"):
        priority = (4 if errors else 2 if doubts else 1) + min(3, max(0, errors + doubts - 1))
        priority += int(returned)
    return dict(
        subject=latest["subject"], topic=latest["topic"], status=status,
        model_topic=bool("model_topic" in latest.keys() and latest["model_topic"]),
        manual=bool(latest["mark"]), latest_id=latest["message_id"], updated_at=latest["created_at"],
        questions=len(valid), confused=sum(r["kind"] == "confused" for r in valid),
        mistakes=sum(r["kind"] == "mistake" for r in valid), days=len({day(r) for r in valid}),
        rounds=len(current), error_rounds=errors, doubt_rounds=doubts,
        returned=returned, stale=stale, priority=priority,
        recent=[dict(at=r["created_at"], kind=r["kind"]) for r in rows[:5]],
    )


def _visible(conn, workspace):
    # Use only learner message metadata. Never load chat content or attachments.
    rows = conn.execute("""
        WITH RECURSIVE superseded(id,session_id) AS (
            SELECT old.id,old.session_id FROM messages old
            JOIN sessions os ON os.id=old.session_id
            WHERE old.role='user' AND json_valid(os.preferences_json)
              AND COALESCE(json_extract(os.preferences_json,'$.workspace_id'),'')=?1
              AND EXISTS (
                  SELECT 1 FROM messages newer
                  WHERE newer.parent_message_id IS old.parent_message_id
                    AND newer.session_id=old.session_id AND newer.role='user' AND newer.id>old.id
              )
            UNION
            SELECT m.id,m.session_id FROM messages m
            JOIN superseded p ON p.id=m.parent_message_id AND p.session_id=m.session_id
        )
        SELECT q.message_id,q.subject,q.topic,q.kind,q.mark,m.created_at,
               CASE WHEN json_valid(m.metadata_json) THEN json_extract(m.metadata_json,'$.study_topic') END AS model_topic,
               CASE WHEN p.role='assistant' THEN p.parent_message_id ELSE p.id END AS prior_id
        FROM question_memory q
        JOIN messages m ON m.id=q.message_id
        LEFT JOIN messages p ON p.id=m.parent_message_id AND p.session_id=m.session_id
        JOIN sessions s ON s.id=m.session_id
        WHERE m.role='user' AND s.deleted_at IS NULL
          AND json_valid(s.preferences_json)
          AND COALESCE(json_extract(s.preferences_json,'$.workspace_id'),'')=?1
          AND COALESCE(json_extract(s.preferences_json,'$.archived'),0)=0
          AND q.mark IS NOT 'test'
          AND q.message_id NOT IN (SELECT id FROM superseded)
        ORDER BY m.created_at DESC, q.message_id DESC
    """, (workspace,))
    groups = defaultdict(list)
    for row in rows:
        groups[row["subject"], row["topic"]].append(row)
    return groups


def profile(db_path: Path, workspace: str, command: dict | None = None):
    with PracticeStore(db_path).connect() as conn:
        conn.execute("BEGIN IMMEDIATE" if command else "BEGIN")
        enabled, _ = _preferences(conn, workspace)
        action = (command or {}).get("action")
        if action in ("pause", "resume"):
            target = action == "resume"
            if target != enabled:
                conn.execute("""
                    INSERT INTO question_memory_preferences(workspace,enabled,after_id)
                    VALUES (?,?,(SELECT COALESCE(MAX(id),0) FROM messages))
                    ON CONFLICT(workspace) DO UPDATE SET
                        enabled=excluded.enabled, after_id=excluded.after_id
                """, (workspace, target))
                enabled = target
        from .subject_recall import preference, select_topics

        if workspace and action in ("allow_recall", "disable_recall"):
            conn.execute("""
                INSERT INTO subject_recall(workspace,enabled) VALUES (?,?)
                ON CONFLICT(workspace) DO UPDATE SET enabled=excluded.enabled
            """, (workspace, action == "allow_recall"))
        topics = _visible(conn, workspace)
        if action in ("resolve", "ignore", "undo"):
            key = (command.get("subject"), command.get("topic"))
            group = topics.get(key)
            if not group or group[0]["message_id"] != command.get("latest_id"):
                raise ReviewConflict("该主题已有变化，请刷新后重试。")
            mark = {"resolve": "resolved", "ignore": "ignored", "undo": None}[action]
            conn.execute("UPDATE question_memory SET mark=? WHERE message_id=?",
                         (mark, group[0]["message_id"]))
            group[0] = dict(group[0], mark=mark)
        now = time.time()
        recall = preference(conn, workspace)
        conn.commit()
        from .subject_files import current
        items = current(db_path, workspace, topics, now)
        from .study_memory import view
        try:
            memory = view(db_path, workspace, command, progress=enabled and recall) if workspace else None
        except (OSError, ValueError, sqlite3.Error):
            if action == "save_memory":
                raise ReviewConflict("保存失败，请刷新并检查记忆文件及三个标题。") from None
            memory = None
        return dict(enabled=enabled, topics=items, recall_enabled=recall, study_memory=memory,
                    recall_topics=select_topics(items) if enabled and recall else [])
