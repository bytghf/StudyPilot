"""纸笔成绩保存在卷库。用户主动开启专项诊断时，仅传专题，不复制试题。"""

from __future__ import annotations

import json
import time

from .diagnostic_lessons import LESSONS, recommend_lesson
from .diagnostics import DiagnosticStore
from .papers import PaperStore, _detail, _match, _metadata, _require_open
from .storage import ReviewConflict


def _record(row):
    result = json.loads(row["receipt"])
    return dict(result, attempt_id=row["attempt_id"], revision=row["revision"],
                created_at=row["created_at"])


def _update(conn, record):
    receipt = {k: v for k, v in record.items() if k not in ("attempt_id", "revision", "created_at")}
    conn.execute("UPDATE paper_results SET receipt=? WHERE attempt_id=?",
                 (json.dumps(receipt, ensure_ascii=False), record["attempt_id"]))


def _check(conn, paper_id, revision):
    meta = _metadata(conn, paper_id)
    _require_open(meta)
    _match(meta, paper_id, revision)


def _attempt(conn, paper_id, attempt_id):
    return conn.execute("SELECT * FROM paper_results WHERE paper_id=? AND attempt_id=?",
                        (paper_id, attempt_id)).fetchone()


def history(store: PaperStore, paper_id, revision):
    with store.transaction() as conn:
        _check(conn, paper_id, revision)
        records = conn.execute(
            """SELECT * FROM paper_results WHERE paper_id=?
               ORDER BY created_at DESC,rowid DESC LIMIT 50""", (paper_id,)
        )
        current = _metadata(conn, paper_id)
        # 按作答时间排列，只比较当前版本、同结构满分且无争议的记录。
        comparable = conn.execute("""
            SELECT p.title,r.created_at,r.attempt_id,
                   json_extract(r.receipt,'$.earned') AS earned
            FROM paper_results r JOIN papers p ON p.id=r.paper_id
            WHERE p.subject=? AND p.structure=? AND p.total=? AND p.item_count=?
              AND p.sealed=0 AND r.revision=p.revision
              AND (CASE WHEN p.mode='real' THEN 'real' ELSE 'sample' END)=?
              AND json_extract(r.receipt,'$.disputed')=0
              AND json_extract(r.receipt,'$.possible')=p.total
            ORDER BY r.created_at DESC,r.rowid DESC LIMIT 8""",
            (current["subject"],current["structure"],current["total"],current["count"],current["mode"]),
        )
        return {"records": [_record(row) for row in records],
                "comparable": [dict(row) for row in comparable]}


def record_score(store: PaperStore, paper_id, *, revision, attempt_id, scores):
    with store.transaction(write=True) as conn:
        _check(conn, paper_id, revision)
        existing = _attempt(conn, paper_id, attempt_id)
        if existing:
            saved = _record(existing)
            if saved["revision"] != revision or scores != [x["score"] for x in saved["rows"]]:
                raise ReviewConflict("本次成绩已保存，不能复用同一编号修改结果。")
            return saved
        if conn.execute("SELECT 1 FROM paper_results WHERE attempt_id=?", (attempt_id,)).fetchone():
            raise ReviewConflict("成绩编号已使用，请刷新试卷后重新提交。")
        paper = _detail(conn, paper_id)
        if not scores or len(scores) != len(paper["items"]):
            raise ValueError("请逐题填写实际得分或勾选争议。")
        entries = []
        for item, score in zip(paper["items"], scores, strict=True):
            if score is not None and not 0 <= score <= item["points"]:
                raise ValueError(f"第 {item['number']} 题得分超出分值。")
            # 自动建议只用于选课。试卷题干与答案均不写入普通题库。
            lesson = recommend_lesson(" ".join(item[k] for k in ("topic", "chapter", "question")))
            if lesson and ((lesson == "integral") == (paper["subject"] == "408")):
                lesson = None
            entries.append(dict(number=item["number"], points=item["points"], score=score,
                                topic=item["topic"], recommended=lesson, run_id=None))
        counted = [x for x in entries if x["score"] is not None]
        result = dict(earned=sum(x["score"] for x in counted),
                      possible=sum(x["points"] for x in counted),
                      disputed=len(entries) - len(counted), rows=entries)
        conn.execute(
            """INSERT INTO paper_results(attempt_id,paper_id,revision,receipt,created_at)
               VALUES(?,?,?,?,?)""",
            (attempt_id, paper_id, revision, json.dumps(result, ensure_ascii=False), time.time()),
        )
        return _record(_attempt(conn, paper_id, attempt_id))


def start_diagnosis(store: PaperStore, session_db, paper_id, *, revision, attempt_id, index, lesson):
    with store.transaction(write=True) as conn:
        _check(conn, paper_id, revision)
        row = _attempt(conn, paper_id, attempt_id)
        if not row:
            raise LookupError("未找到本次成绩。")
        record = _record(row)
        if not 0 <= index < len(record["rows"]):
            raise ValueError("未找到这一小题。")
        item = record["rows"][index]
        if item["score"] is None or item["score"] == item["points"]:
            raise ValueError("仅对已确认扣分的题目开启补练。")
        if item["run_id"]:
            return {"run_id": item["run_id"]}
        subject = _metadata(conn, paper_id)["subject"]
        if lesson not in LESSONS or (lesson == "integral") == (subject == "408"):
            raise ValueError("请选择同一科目的练习专题。")
        # 先将本地练习以固定编号去重，即使在写回关联前进程退出，重试也不会新开一轮。
        current = DiagnosticStore(session_db).view(command={
            "action": "start", "request_id": f"paper_{paper_id}_{attempt_id}_{index}",
            "lesson": lesson, "reason": "纸笔练习后的自主诊断",
        })["current"]
        item.update(run_id=current["run_id"], recommended=lesson)
        _update(conn, record)
        return {"run_id": item["run_id"]}
