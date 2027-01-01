"""专题诊断与延迟复测。所有证据只属于当前工作区的本机题库。"""
from __future__ import annotations

from collections.abc import Callable
from hashlib import sha256
import json
import secrets
import sqlite3
import time
from typing import Any
from uuid import uuid4

from .diagnostic_lessons import LESSONS, grade, make_question, recommend_lesson
from .storage import PracticeStore, ReviewConflict

RETEST_DELAY = 24 * 3600
MAX_SQL_ID = 2**63 - 1


def initialize(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS diagnostic_runs (
            run_id TEXT PRIMARY KEY,
            entry_id INTEGER REFERENCES notebook_entries(id) ON DELETE CASCADE,
            lesson TEXT NOT NULL, revision INTEGER NOT NULL,
            state_json TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_diagnostic_entry ON diagnostic_runs(entry_id)")
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='diagnostic_edges'"
    ).fetchone():
        conn.execute("""
            CREATE TABLE diagnostic_edges (
                lesson TEXT NOT NULL, prerequisite TEXT NOT NULL, dependent TEXT NOT NULL,
                PRIMARY KEY (lesson, prerequisite, dependent)
            )
        """)
        conn.executemany(
            "INSERT INTO diagnostic_edges VALUES (?, ?, ?)",
            [(key, a, b) for key, lesson in LESSONS.items() for a, b in lesson["edges"]],
        )


def _order(lesson: str, edges: list) -> list[str]:
    """按依赖关系安排诊断和补练，互不依赖时保持教材次序。"""
    skills = LESSONS[lesson]["skills"]
    incoming = {k: set() for k in skills}
    for a, b in edges:
        if a not in skills or b not in skills:
            raise ValueError("请选择当前专题中的知识点。")
        if a == b or a in incoming[b]:
            raise ValueError("不能添加自身依赖或重复关系。")
        incoming[b].add(a)
    order = []
    while incoming:
        skill = next((k for k, parents in incoming.items() if not parents), None)
        if skill is None:
            raise ValueError("这些前置关系形成了循环，请检查先后顺序。")
        order.append(skill)
        del incoming[skill]
        for parents in incoming.values():
            parents.discard(skill)
    if any(a == "apply" for a, _ in edges):
        raise ValueError("综合应用是最后一步，不能作为基础知识的前置项。")
    return order


def _edges(conn: sqlite3.Connection, lesson: str) -> list[list[str]]:
    return [list(r) for r in conn.execute(
        "SELECT prerequisite, dependent FROM diagnostic_edges WHERE lesson=? ORDER BY 1,2",
        (lesson,),
    )]


def _set_edges(conn: sqlite3.Connection, cmd: dict) -> None:
    key, edges, previous = cmd["lesson"], cmd.get("edges"), cmd.get("previous_edges")
    if edges is None or previous is None:
        raise ValueError("请同时提供原有关系和修改后的关系。")
    _order(key, edges)
    live = _edges(conn, key)
    canonical = sorted([list(pair) for pair in edges])
    if live == canonical:
        return
    if live != sorted([list(pair) for pair in previous]):
        raise ReviewConflict("前置关系已在其他页面修改，请刷新后重试。")
    conn.execute("DELETE FROM diagnostic_edges WHERE lesson=?", (key,))
    conn.executemany(
        "INSERT INTO diagnostic_edges VALUES (?, ?, ?)", [(key, a, b) for a, b in canonical]
    )


def _entry(conn: sqlite3.Connection, entry_id: int | None) -> dict | None:
    if entry_id is None:
        return None
    row = conn.execute(
        """SELECT n.id,n.question,n.user_answer,n.result,n.is_correct FROM notebook_entries n
           LEFT JOIN sessions s ON s.id=n.session_id WHERE n.id=?
           AND (n.session_id IS NULL OR s.deleted_at IS NULL)
           AND COALESCE(n.result,'')!='voided'""", (entry_id,),
    ).fetchone()
    if row is None:
        raise LookupError("题目已删除或作废，请从题库重新选择。")
    return dict(id=row["id"], question=row["question"], user_answer=row["user_answer"] or "",
                result=row["result"] or ("correct" if row["is_correct"] else "incorrect"),
                recommended=recommend_lesson(row["question"]))


def _runs(conn: sqlite3.Connection) -> dict[str, dict]:
    rows = conn.execute("""
        SELECT d.* FROM diagnostic_runs d LEFT JOIN notebook_entries n ON n.id=d.entry_id
        LEFT JOIN sessions s ON s.id=n.session_id
        WHERE d.entry_id IS NULL OR (
            n.id IS NOT NULL AND (n.session_id IS NULL OR s.deleted_at IS NULL)
            AND COALESCE(n.result,'')!='voided'
        ) ORDER BY d.updated_at DESC, d.rowid DESC
    """)
    return {r["run_id"]: dict(run_id=r["run_id"], entry_id=r["entry_id"], lesson=r["lesson"],
                              revision=r["revision"], created_at=r["created_at"],
                              updated_at=r["updated_at"], state=json.loads(r["state_json"]))
            for r in rows}


def _stage(state: dict, now: float) -> str:
    if state["stage"] == "waiting" and now >= state["due_at"]:
        return "retest"
    return state["stage"]


def _issue(run: dict, stage: str, skill: str, now: float, recent: set[str]) -> None:
    state = run["state"]
    previous = {a["prompt"] for a in state["attempts"] if a["skill"] == skill}
    last = [a["prompt"] for a in state["attempts"] if a["skill"] == skill][-1:]
    # 至少与最近一道不同，综合复测不能重用本轮已做过的题。
    start = secrets.randbits(48)
    for n in range(100):
        question = make_question(run["lesson"], skill, stage, start + n)
        prompt = question["prompt"]
        if prompt in last or (stage == "retest" and prompt in previous):
            continue
        if n < 24 and prompt in recent | previous:
            continue
        if n < 60 and prompt in previous:
            continue
        if not grade(question, question["answer"]):
            raise ValueError("练习校验未通过，本次未记分。")
        state.update(stage=stage, pending=question, skill=skill, hinted=False, shown_at=now,
                     due_at=None)
        return
    raise ReviewConflict("暂时无法生成不同的练习，请刷新后重试。")


def _new_run(conn, cmd, now, recent):
    key = cmd["lesson"]
    entry = _entry(conn, cmd.get("entry_id"))
    reason = (cmd.get("reason") or "").strip()
    order = _order(key, _edges(conn, key))
    state = dict(
        version=1, reason=reason, note="", attempts=[], weak=[], operations={},
        source=entry["question"] if entry else reason or "自主诊断",
        original_answer=entry["user_answer"] if entry else None,
        original_result=entry["result"] if entry else None,
        summary="尚未评估。先独立完成三道小题，再判断哪一步需要补练。",
        remaining=[k for k in order if k != "apply"], drills=[],
    )
    run = dict(run_id=uuid4().hex, entry_id=cmd.get("entry_id"), lesson=key, revision=0,
               created_at=now, updated_at=now, state=state)
    _issue(run, "diagnostic", state["remaining"].pop(0), now, recent)
    return run


def _from_diagnosis(run, now, recent):
    state = run["state"]
    if state["remaining"]:
        _issue(run, "diagnostic", state["remaining"].pop(0), now, recent)
        return
    skills = LESSONS[run["lesson"]]["skills"]
    # 仅独立作答错误视为薄弱证据。使用过提示也要独立验证，但不直接判弱。
    state["drills"] = [
        a["skill"] for a in state["attempts"] if not a["correct"] or not a["independent"]
    ]
    if state["drills"]:
        names = "、".join(skills[k] for k in state["weak"])
        state["summary"] = (f"独立作答出错的步骤为{names}。只补练出错或参考了提示、资料的环节。"
                            if names else "有些题参考了提示或资料，先换题独立验证，暂不判为薄弱。")
        _issue(run, "drill", state["drills"].pop(0), now, recent)
    else:
        state["summary"] = "三项基础均独立答对。若原题出错，可能是审题或计算失误，再用综合变式验证。"
        _issue(run, "variant", "apply", now, recent)


def _answer(run, cmd, now, recent):
    state = run["state"]
    phase = _stage(state, now)
    if phase not in ("diagnostic", "drill", "variant", "retest"):
        raise ReviewConflict("当前没有可提交的题目，请刷新查看进度。")
    value = (cmd.get("answer") or "").strip()
    if not value or not isinstance(cmd.get("independent"), bool):
        raise ValueError("请填写答案，并确认是否独立完成。")
    question = state["pending"]
    correct = grade(question, value)
    solo = cmd["independent"] and not state["hinted"]
    skill = state["skill"]
    record = dict(
        skill=skill, stage=phase, prompt=question["prompt"], answer=question["answer"],
        explanation=question["explanation"], user_answer=value, correct=correct, independent=solo,
        hints_used=1 if state["hinted"] else 0, recorded_at=now,
        response_time=round(max(0, now - (now if state["stage"] == "waiting" else state["shown_at"])), 2),
        due_at=state.get("due_at"),
    )
    state["attempts"].append(record)
    if solo and not correct and skill not in state["weak"]:
        state["weak"].append(skill)
    if solo and correct and skill in state["weak"]:
        state["weak"].remove(skill)
    if phase == "diagnostic":
        _from_diagnosis(run, now, recent)
    elif not (correct and solo):
        state["summary"] = (
            "本题借助了帮助，请换一道题独立完成。" if not solo
            else "这一步还需要巩固。对照方法卡检查条件，再做一道针对练习。"
        )
        _issue(run, "drill", skill, now, recent)
    elif phase == "drill":
        if state["drills"]:
            state["summary"] = "这一步已独立答对，继续核对剩余环节。"
            _issue(run, "drill", state["drills"].pop(0), now, recent)
        else:
            state["summary"] = "补练已独立通过，换一道综合题检验能否迁移。"
            _issue(run, "variant", "apply", now, recent)
    elif phase == "variant":
        _issue(run, "retest", "apply", now, recent)
        state.update(stage="waiting", due_at=now + RETEST_DELAY,
                     summary="综合变式已独立答对。24 小时后用一道新题复测。")
    else:
        state.update(stage="done", pending=None, due_at=None,
                     summary="延迟复测已独立答对。结论仅适用于本次练习涉及的知识点。")


def _profile(key: str, runs: dict, edges: list) -> dict:
    lesson = LESSONS[key]
    stats = {}
    for skill in lesson["skills"]:
        records = sorted((
            answer for run in runs.values()
            if run["lesson"] == key and run["state"]["stage"] != "disputed"
            for answer in run["state"]["attempts"] if answer["skill"] == skill
        ), key=lambda a: a["recorded_at"])
        solo = [r for r in records if r["independent"]]
        if not records:
            status = "未评估"
        elif not solo:
            status = "待独立验证"
        elif not solo[-1]["correct"]:
            status = "需补练"
        elif not records[-1]["independent"]:
            status = "待独立验证"
        elif solo[-1]["stage"] == "retest":
            status = "复测通过"
        elif solo[-1]["stage"] == "variant":
            status = "待复测"
        else:
            status = "独立答对"
        stats[skill] = dict(independent=len(solo), correct=sum(a["correct"] for a in solo),
                            assisted=len(records)-len(solo), status=status)
    return dict(id=key, title=lesson["title"], subject=lesson["subject"],
                skills=lesson["skills"], cards=lesson["cards"], edges=edges, stats=stats)


def _summary(run, now):
    state = run["state"]
    phase = _stage(state, now)
    summary = "已到复测时间，请独立完成新题。" if phase == "retest" else state["summary"]
    return dict(
        run_id=run["run_id"], entry_id=run["entry_id"], source=state["source"][:180],
        lesson=run["lesson"], stage=phase, revision=run["revision"],
        created_at=run["created_at"], updated_at=run["updated_at"], due_at=state["due_at"],
        summary=summary, weak=state["weak"], count=len(state["attempts"]),
    )


def _detail(run, now):
    result = _summary(run, now)
    state = run["state"]
    question = None
    if result["stage"] in ("diagnostic", "drill", "variant", "retest"):
        pending = state["pending"]
        question = dict(prompt=pending["prompt"], format=pending["format"],
                        hint=pending["hint"] if state["hinted"] else None,
                        skill=state["skill"], stage=result["stage"])
    return dict(result, source=state["source"], reason=state["reason"], note=state["note"],
                question=question, attempts=state["attempts"])


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _write(conn, run, now, request, digest):
    before = run["revision"]
    run["revision"] += 1
    run["updated_at"] = now
    run["state"]["operations"][request] = digest
    if not before:
        conn.execute(
            """INSERT INTO diagnostic_runs
               (run_id,entry_id,lesson,revision,state_json,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?)""",
            (run["run_id"], run["entry_id"], run["lesson"], 1, _json(run["state"]), now, now),
        )
    else:
        updated = conn.execute(
            """UPDATE diagnostic_runs SET revision=?,state_json=?,updated_at=?
               WHERE run_id=? AND revision=?""",
            (run["revision"], _json(run["state"]), now, run["run_id"], before),
        )
        if updated.rowcount != 1:
            raise ReviewConflict("作答进度已更新，请刷新。")


def _execute(conn, runs, cmd, now):
    action, request = cmd["action"], cmd["request_id"]
    if action in ("start", "edges") and cmd.get("lesson") not in LESSONS:
        raise ValueError("请选择支持的练习专题。")
    if action == "edges":
        _set_edges(conn, cmd)
        return None
    digest = sha256(_json(cmd).encode()).hexdigest()
    for existing in runs.values():
        seen = existing["state"]["operations"].get(request)
        if seen is not None:
            if seen != digest:
                raise ReviewConflict("该提交编号已用于其他操作，请刷新后再试。")
            return existing
    recent = {
        a["prompt"] for row in list(runs.values())[:10] for a in row["state"]["attempts"][-20:]
    }
    if action == "start":
        run = _new_run(conn, cmd, now, recent)
        runs[run["run_id"]] = run
    else:
        run = runs.get(cmd.get("run_id"))
        if run is None:
            raise LookupError("练习不存在或原题已不可用。")
        if run["revision"] != cmd.get("revision"):
            raise ReviewConflict("练习已更新，请刷新后继续。")
        state = run["state"]
        if action == "answer":
            _answer(run, cmd, now, recent)
        elif action == "hint":
            if _stage(state, now) not in ("diagnostic", "drill", "variant", "retest"):
                raise ReviewConflict("当前没有可查看提示的题目。")
            state["hinted"] = True
        elif action == "note":
            if cmd.get("note") is None:
                raise ValueError("请提供要保存的笔记。")
            state["note"] = cmd["note"].strip()
        elif action == "dispute":
            state.update(stage="disputed", pending=None, due_at=None, weak=[],
                         summary="本轮已标记争议，记录保留，不计入知识点统计。")
        else:
            raise ValueError("不支持的练习操作。")
    _write(conn, run, now, request, digest)
    return run


class DiagnosticStore:
    """读取与提交使用同一工作区事务，时钟仅由服务端提供。"""

    def __init__(self, db_path, clock: Callable[[], float] = time.time):
        self.practice = PracticeStore(db_path)
        self.clock = clock

    def view(self, *, run_id=None, entry_id=None, command=None):
        with self.practice.connect() as conn:
            # 打开到期题会开始计时，不将等待复测的整段时间计入答题用时。
            conn.execute("BEGIN IMMEDIATE" if command or run_id else "BEGIN")
            now = self.clock()
            runs = _runs(conn)
            if command:
                run = _execute(conn, runs, command, now)
            else:
                run = runs.get(run_id)
                if run_id and not run:
                    raise LookupError("练习不存在或原题已不可用。")
            if run:
                entry_id = run["entry_id"]
                state = run["state"]
                if state["stage"] == "waiting" and _stage(state, now) == "retest":
                    state.update(stage="retest", shown_at=now)
                    conn.execute("UPDATE diagnostic_runs SET state_json=? WHERE run_id=?",
                                 (_json(state), run["run_id"]))
            entry = _entry(conn, entry_id)
            if run and entry:
                # 记录可能迁移到新题号，也可能在诊断后重答。保留当前题号，回看当时的内容。
                entry.update(
                    question=state["source"],
                    user_answer=state.get("original_answer", entry["user_answer"]),
                    result=state.get("original_result", entry["result"]),
                    recommended=recommend_lesson(state["source"]),
                )
            result = dict(
                now=now, entry=entry,
                lessons=[_profile(key, runs, _edges(conn, key)) for key in LESSONS],
                runs=[_summary(r, now) for r in sorted(
                    runs.values(), key=lambda r: r["updated_at"], reverse=True
                )],
                current=_detail(run, now) if run else None,
            )
            return result
