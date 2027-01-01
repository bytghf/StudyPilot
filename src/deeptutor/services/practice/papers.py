"""当前工作区的独立卷库。目录与正文分开，封存状态先于题目读取。"""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from .diagnostic_lessons import LESSONS, grade, make_question
from .storage import PracticeStore, ReviewConflict


SUBJECTS = {"408": "408", "math1": "数学一", "math2": "数学二"}
SUMMARY = """id,subject,year,mode,sealed,revision,updated_at,
             CASE WHEN sealed=0 THEN title ELSE '' END AS title,
             CASE WHEN sealed=0 THEN structure ELSE '' END AS structure,
             CASE WHEN sealed=0 THEN item_count ELSE 0 END AS count,
             CASE WHEN sealed=0 THEN total ELSE 0 END AS total"""
KEY = "subject=? AND year=? AND mode=?"


def _key(subject, year, mode, edition=1):
    if subject not in SUBJECTS or mode not in ("real", "sample") or not 1980 <= year <= 2100:
        raise ValueError("请核对卷种、年份和资料类型。")
    # 保留每年一套原始样本用于回测，额外练习单独编号，不改变已有卷库。
    if not 1 <= edition <= 999 or (mode != "sample" and edition != 1):
        raise ValueError("仅原创练习允许保存同年多套。")
    return subject, year, mode if edition == 1 else f"sample:{edition}"


def _summary(row):
    if row is None:
        raise LookupError("未找到这份试卷，请刷新目录。")
    data = {**dict(row), "sealed": bool(row["sealed"])}
    if data["mode"].startswith("sample:"):
        data.update(edition=int(data["mode"].split(":")[1]), mode="sample")
    return data


def _require_open(summary):
    if summary and summary["sealed"]:
        raise ReviewConflict("该年份已封存，不能预览、读取或修改试题。")


def _match(summary, paper_id, revision):
    if summary:
        if summary["id"] != paper_id or summary["revision"] != revision:
            raise ReviewConflict("该年份已有试卷或内容已更新，请刷新目录后重试。")
    elif paper_id is not None or revision is not None:
        raise ReviewConflict("试卷不在当前卷种、年份或工作区内。")


def _metadata(conn, paper_id):
    row = conn.execute(f"SELECT {SUMMARY} FROM papers WHERE id=?", (paper_id,)).fetchone()
    return _summary(row)


def _lookup(conn, key):
    row = conn.execute(f"SELECT {SUMMARY} FROM papers WHERE {KEY}", key).fetchone()
    return _summary(row) if row else None


def _detail(conn, paper_id):
    summary = _metadata(conn, paper_id)
    _require_open(summary)
    content = conn.execute("SELECT items FROM paper_contents WHERE id=?", (paper_id,)).fetchone()
    return dict(summary, items=json.loads(content[0]) if content else [])


class PaperStore:
    """独立文件避免卷面随聊天数据库导出、自动检索或用于普通练习。"""

    def __init__(self, session_db):
        path = Path(session_db)
        self.db_path = path.with_name(path.name + ".papers.sqlite3")
        self._db = PracticeStore(self.db_path)
        with self._db.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS papers(
                    id TEXT PRIMARY KEY, subject TEXT NOT NULL, year INTEGER NOT NULL,
                    mode TEXT NOT NULL, sealed INTEGER NOT NULL, revision INTEGER NOT NULL,
                    title TEXT NOT NULL DEFAULT '', structure TEXT NOT NULL DEFAULT '',
                    item_count INTEGER NOT NULL DEFAULT 0, total REAL NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL, UNIQUE(subject,year,mode)
                );
                CREATE TABLE IF NOT EXISTS paper_contents(
                    id TEXT PRIMARY KEY REFERENCES papers(id) ON DELETE CASCADE,
                    items TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS paper_results(
                    attempt_id TEXT PRIMARY KEY,
                    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL, receipt TEXT NOT NULL, created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS paper_scores_by_id ON paper_results(paper_id,created_at);
            """)

    @contextmanager
    def transaction(self, *, write=False):
        with self._db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn

    def catalog(self):
        with self.transaction() as conn:
            rows = conn.execute(
                f"SELECT {SUMMARY} FROM papers ORDER BY year DESC,subject,mode"
            )
            return {"papers": [_summary(row) for row in rows]}

    def detail(self, paper_id):
        with self.transaction() as conn:
            return _detail(conn, paper_id)

    def check_version(self, paper_id, revision):
        with self.transaction() as conn:
            row = _metadata(conn, paper_id)
            _require_open(row)
            _match(row, paper_id, revision)

    def preview_version(self, subject, year, mode, edition=1):
        with self.transaction() as conn:
            row = _lookup(conn, _key(subject, year, mode, edition))
            _require_open(row)
            return (row["id"], row["revision"]) if row else None

    def seal(self, *, subject, year, mode, sealed, id=None, revision=None, edition=1):
        key = _key(subject, year, mode, edition)
        with self.transaction(write=True) as conn:
            existing = _lookup(conn, key)
            _match(existing, id, revision)
            if not existing:
                if not sealed:
                    raise LookupError("没有可解封的记录。")
                id = uuid4().hex
                conn.execute(
                    """INSERT INTO papers(id,subject,year,mode,sealed,revision,updated_at)
                       VALUES(?,?,?,?,1,1,?)""", (id, *key, time.time())
                )
            elif existing["sealed"] != sealed:
                conn.execute(
                    "UPDATE papers SET sealed=?,revision=revision+1,updated_at=? WHERE id=?",
                    (int(sealed), time.time(), id),
                )
            return _metadata(conn, id)

    def save(self, *, subject, year, mode, title, structure, items, id=None, revision=None, edition=1):
        key = _key(subject, year, mode, edition)
        with self.transaction(write=True) as conn:
            existing = _lookup(conn, key)
            _require_open(existing)
            _match(existing, id, revision)
            if not title.strip() or not structure.strip() or not 1 <= len(items) <= 200:
                raise ValueError("请填写试卷标题、结构版本以及 1 至 200 道题。")
            if len({item["number"].strip() for item in items}) != len(items):
                raise ValueError("题号不能重复。综合题可用 1(1)、1(2) 分开记录各小问。")
            for item in items:
                if not all(item[field].strip() for field in
                           ("number", "kind", "chapter", "topic", "question")):
                    raise ValueError("请补齐每题的题号、题型、章节、考点和题干。")
                if not 0 < item["points"] <= 150 or item["points"] % 0.5:
                    raise ValueError("分值应为 0.5 的正整数倍。")
            total = sum(item["points"] for item in items)
            if total > 150:
                raise ValueError("整卷超过 150 分，请检查分值和重复的小问。")
            payload = json.dumps(items, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            if len(payload.encode()) > 4 * 1024 * 1024:
                raise ValueError("试题文字超过 4 MiB，请精简后再保存。")
            fields = title, structure, len(items), total, time.time()
            if not existing:
                id = uuid4().hex
                conn.execute(
                    """INSERT INTO papers(id,subject,year,mode,sealed,revision,title,structure,
                                          item_count,total,updated_at)
                       VALUES(?,?,?,?,0,1,?,?,?,?,?)""", (id, *key, *fields)
                )
            else:
                conn.execute(
                    """UPDATE papers SET title=?,structure=?,item_count=?,total=?,updated_at=?,
                       revision=revision+1 WHERE id=?""", (*fields, id)
                )
            conn.execute(
                """INSERT INTO paper_contents(id,items) VALUES(?,?)
                   ON CONFLICT(id) DO UPDATE SET items=excluded.items""", (id, payload)
            )
            return _detail(conn, id)


def example(subject, year):
    """原创小卷只演示整理和打印，不标记为历年试题。"""
    _key(subject, year, "sample")
    lessons = ["paging", "arq"] if subject == "408" else ["integral"]
    items = []
    for lesson in lessons:
        data = LESSONS[lesson]
        for skill, label in data["skills"].items():
            applied = skill == "apply"
            phase = "variant" if applied else "diagnostic"
            question = make_question(lesson, skill, phase, year * 100 + len(items))
            if not grade(question, question["answer"]):
                raise ValueError("示例题校验失败，本次未生成试卷。")
            items.append(dict(
                number=str(len(items) + 1), kind="计算题" if applied else "填空题",
                points=8 if applied else 4, chapter=data["title"], topic=label,
                question=question["prompt"] + "\n" + question["format"],
                answer=question["answer"], explanation=question["explanation"], page=1,
            ))
    return dict(subject=subject, year=year, mode="sample", structure="原创专题练习 v1",
                title=f"{SUBJECTS[subject]} · 原创专题练习（{year} 年示例）", items=items)
