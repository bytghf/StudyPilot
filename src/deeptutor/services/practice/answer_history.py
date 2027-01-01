"""普通答题的本机历史。与专项复习和单独的掌握度测评各自保存。"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import sqlite3
from typing import Any

from deeptutor.core.assessment import ASSESSMENT_RESULTS


class AnswerConflict(ValueError):
    """提交编号冲突，或判定对应的作答已被下一次作答替代。"""


def initialize(conn: sqlite3.Connection) -> None:
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_answer_history'"
    ).fetchone():
        return
    # 放在原有题库迁移之后。升级最多能找回每题最后一次保存的答案。
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    conn.execute("""
        CREATE TABLE notebook_answer_history (
            history_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            request_id TEXT,
            snapshot_json TEXT NOT NULL,
            recorded_at TEXT NOT NULL,
            UNIQUE(entry_id, request_id)
        )
    """)
    conn.execute(
        "CREATE INDEX idx_notebook_answer_history ON notebook_answer_history(entry_id, history_id)"
    )
    for row in conn.execute("""
        SELECT * FROM notebook_entries
        WHERE (source = 'deep_question' OR (source = 'book' AND origin_type = 'document_analysis'))
          AND (trim(COALESCE(user_answer, '')) != '' OR user_answer_images_json != '[]')
          AND id NOT IN (SELECT notebook_entry_id FROM assessment_attempts
                         WHERE notebook_entry_id IS NOT NULL)
    """):
        save(conn, row, {}, legacy=True)


def _decoded(text: str | None, default):
    try:
        value = json.loads(text or "")
    except ValueError:
        return default
    return value if isinstance(value, type(default)) else default


def _snapshot(row: sqlite3.Row, item: dict, legacy: bool) -> dict:
    result = row["result"]
    if result not in ASSESSMENT_RESULTS:
        result = "correct" if row["is_correct"] else "incorrect"
    hints = row["hints_used"] if item.get("hints_used") is not None else None
    seconds = row["response_time"]
    # 旧系统的零次提示是默认值，不能据此推断学生是否独立完成。
    return {
        "question": row["question"],
        "question_type": row["question_type"],
        "options": _decoded(row["options_json"], {}),
        "correct_answer": row["correct_answer"],
        "user_answer": row["user_answer"] or "",
        "image_count": len(_decoded(row["user_answer_images_json"], [])),
        "result": result,
        "hints_used": hints,
        "response_time": seconds if isinstance(seconds, (int, float))
        and math.isfinite(seconds) and seconds >= 0 else None,
        "independent": False if hints else item.get("independent"),
        "legacy": legacy,
    }


def save(conn: sqlite3.Connection, row: sqlite3.Row, item: dict, *, legacy=False) -> None:
    snap = _snapshot(row, item, legacy)
    if not snap["user_answer"].strip() and not snap["image_count"]:
        return
    if item.get("_image_signature"):
        # 只在本机比对重试，不返回给客户端或写入独立题库导出。
        snap["_image_signature"] = item["_image_signature"]
    recorded = datetime.fromtimestamp(row["updated_at"], timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO notebook_answer_history(entry_id, request_id, snapshot_json, recorded_at)
           VALUES (?, ?, ?, ?)""",
        (row["id"], item.get("request_id"), json.dumps(snap, ensure_ascii=False), recorded),
    )


def is_replay(conn: sqlite3.Connection, row: sqlite3.Row, item: dict) -> bool:
    key = item.get("request_id")
    if not key:
        return False
    prev = conn.execute(
        "SELECT snapshot_json FROM notebook_answer_history WHERE entry_id=? AND request_id=?",
        (row["id"], key),
    ).fetchone()
    if not prev:
        return False
    old = json.loads(prev[0])
    if (
        old["question"] != item["question"].strip()
        or old["user_answer"] != (item.get("user_answer") or "")
        or old["question_type"] != (item.get("question_type") or "")
        or old["options"] != (item.get("options") or {})
        or old["independent"] != (False if item.get("hints_used") else item.get("independent"))
        or old["hints_used"] != item.get("hints_used")
        or old["response_time"] != item.get("response_time")
        or old["correct_answer"] != (item.get("correct_answer") or "")
        or old["image_count"] != len(item.get("user_answer_images") or [])
        or old.get("_image_signature") != item.get("_image_signature")
    ):
        raise AnswerConflict("该提交编号已用于其他作答，请重新提交。")
    return True


def latest(conn: sqlite3.Connection, entry_id: int) -> sqlite3.Row | None:
    return conn.execute(
        """SELECT history_id, request_id, snapshot_json FROM notebook_answer_history
           WHERE entry_id=? ORDER BY history_id DESC LIMIT 1""",
        (entry_id,),
    ).fetchone()


def verify_current(conn: sqlite3.Connection, entry_id: int, request_id: str | None) -> None:
    current = latest(conn, entry_id)
    if (current["request_id"] if current else None) != request_id:
        raise AnswerConflict("判定未匹配当前作答，已保留原记录。")


def regrade(conn: sqlite3.Connection, entry_id: int) -> None:
    # 判定只改变对应答案的结果，不增加次数、不改变作答时间。
    last = latest(conn, entry_id)
    if not last:
        return
    row = conn.execute("SELECT * FROM notebook_entries WHERE id=?", (entry_id,)).fetchone()
    before = json.loads(last["snapshot_json"])
    after = _snapshot(row, {}, False)
    if any(before[k] != after[k] for k in (
        "question", "options", "correct_answer", "user_answer", "image_count"
    )):
        return
    if before["result"] != after["result"]:
        before.setdefault("initial_result", before["result"])
        before["result"] = after["result"]
        conn.execute(
            "UPDATE notebook_answer_history SET snapshot_json=? WHERE history_id=?",
            (json.dumps(before, ensure_ascii=False), last["history_id"]),
        )


def read(conn: sqlite3.Connection, entry_id: int, limit: int, offset: int) -> dict[str, Any] | None:
    conn.execute("BEGIN")
    visible = conn.execute(
        """SELECT 1 FROM notebook_entries n LEFT JOIN sessions s ON n.session_id=s.id
           WHERE n.id=? AND (n.session_id IS NULL OR s.deleted_at IS NULL)""",
        (entry_id,),
    ).fetchone()
    if not visible:
        return None
    total = conn.execute(
        "SELECT COUNT(*) FROM notebook_answer_history WHERE entry_id=?", (entry_id,)
    ).fetchone()[0]
    rows = conn.execute(
        """SELECT history_id, recorded_at, snapshot_json FROM notebook_answer_history
           WHERE entry_id=? ORDER BY history_id DESC LIMIT ? OFFSET ?""",
        (entry_id, limit, offset),
    )
    items = []
    for row in rows:
        snap = json.loads(row["snapshot_json"])
        # 历史列表不返回标准答案、附件地址或内部身份。
        items.append({
            "history_id": row["history_id"], "recorded_at": row["recorded_at"],
            **{k: snap[k] for k in (
                "question", "user_answer", "image_count", "result", "hints_used",
                "response_time", "independent", "legacy",
            )},
        })
    return {"items": items, "total": total}
