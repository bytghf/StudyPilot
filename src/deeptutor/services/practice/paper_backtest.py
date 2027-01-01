"""逐年、同卷种和同结构比较。冻结前只查目标年的封存标记。"""

from __future__ import annotations

from collections import Counter
import json
import time
from uuid import uuid4

from .papers import PaperStore, _key
from .storage import ReviewConflict

RULE = "主考点单计-v1"
METHOD = "按年份等权与按先后顺序线性加权-v1"


def _setup(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS paper_backtests(
            id TEXT PRIMARY KEY, subject TEXT NOT NULL, mode TEXT NOT NULL, year INTEGER NOT NULL,
            structure TEXT NOT NULL, frozen TEXT NOT NULL, evaluated TEXT, frozen_at REAL NOT NULL,
            UNIQUE(subject, mode, year, structure)
        )
    """)


def _available(conn, subject, mode, years):
    # 不取标题、结构、题量或考点。允许先建计划，再导入目标试卷。
    rows = conn.execute("SELECT year FROM papers WHERE subject=? AND mode=? AND sealed=1",
                        (subject, mode))
    return set(years).isdisjoint(r[0] for r in rows)


def _labels(conn, paper_id):
    # 仅投影统计字段。答案、解析和题干不进入模型或统计计划。
    rows = conn.execute("""
        SELECT json_extract(j.value,'$.chapter'), json_extract(j.value,'$.topic'),
               json_extract(j.value,'$.kind'), json_extract(j.value,'$.points')
          FROM paper_contents c JOIN papers p ON p.id=c.id, json_each(c.items) j
         WHERE c.id=? AND p.sealed=0
    """, (paper_id,))
    chapters, topics, types = Counter(), Counter(), Counter()
    for chapter, topic, kind, points in rows:
        chapters[chapter] += points
        topics[chapter + " · " + topic] += points
        types[kind] += 1
    if not types:
        raise ValueError("该年份缺少有效分值，请先核对试题。")
    return chapters, topics, types


def _apportion(values, seats):
    # 最大余数法，按半分或整题分配，避免逐项取整改变总量。
    ordered = sorted(values)
    weights = sum(values.values())
    raw = {key: values[key] * seats / weights for key in ordered}
    result = {key: int(raw[key]) for key in ordered}
    by_remainder = sorted(ordered, key=lambda key: result[key] - raw[key])
    for key in by_remainder[:seats - sum(result.values())]:
        result[key] += 1
    return result


def _blueprint(samples, k, total, count, *, weighted):
    score, types, frequency, topic_score = Counter(), Counter(), Counter(), Counter()
    for i, (chapters, topics, kinds) in enumerate(samples, start=1):
        w = i if weighted else 1
        for chapter, points in chapters.items():
            score[chapter] += w * points
        for topic, points in topics.items():
            frequency[topic] += w
            topic_score[topic] += w * points
        for kind, n in kinds.items():
            types[kind] += w * n
    if not 1 <= k <= min(len(frequency), 30):
        raise ValueError(f"考点名额请设为 1 至 {min(len(frequency), 30)}。")
    ranked = sorted(frequency, key=lambda t: (-frequency[t], -topic_score[t], t))
    units = _apportion(score, int(total * 2))
    return dict(chapters={c: n / 2 for c, n in units.items()}, topics=ranked[:k],
                types=_apportion(types, count))


def _unpack(row):
    data = json.loads(row["frozen"])
    return dict(data, result=json.loads(row["evaluated"]) if row["evaluated"] else None)


def _visible(conn, plan):
    return _available(conn, plan["subject"], plan["mode"], [*plan["years"], plan["year"]])


def list_plans(store: PaperStore):
    with store.transaction() as conn:
        _setup(conn)
        blocked = {(r[0], r[1], r[2]) for r in conn.execute(
            "SELECT subject,mode,year FROM papers WHERE sealed=1"
        )}
        plans = []
        for row in conn.execute("SELECT * FROM paper_backtests ORDER BY frozen_at DESC"):
            plan = _unpack(row)
            if not any((plan["subject"], plan["mode"], y) in blocked
                       for y in [plan["year"], *plan["years"]]):
                plans.append(plan)
        return {"plans": plans}


def freeze(store: PaperStore, *, subject, year, mode, structure, k):
    _key(subject, year, mode)
    with store.transaction(write=True) as conn:
        _setup(conn)
        if not _available(conn, subject, mode, [year]):
            raise ReviewConflict("目标年已封存，不能建立回测。")
        existing = conn.execute(
            "SELECT * FROM paper_backtests WHERE subject=? AND mode=? AND year=? AND structure=?",
            (subject, mode, year, structure),
        ).fetchone()
        if existing:
            plan = _unpack(existing)
            if not _visible(conn, plan) or plan["k"] != k:
                raise ReviewConflict("计划已冻结，不能事后更换输入年份或考点名额。")
            return plan
        history = conn.execute("""
            SELECT id,year,revision,item_count,total FROM papers
             WHERE subject=? AND mode=? AND year<? AND structure=? AND sealed=0
                   AND item_count>0 AND (mode!='real' OR total=150)
             ORDER BY year
        """, (subject, mode, year, structure)).fetchall()
        if len(history) < 2:
            raise ValueError("至少需要两套更早、已开放的同结构试卷。真题须各 150 分。")
        if len({(r["total"], r["item_count"]) for r in history}) != 1:
            raise ValueError("历史卷题量或总分不同，请按可比的结构版本分组。")
        years = [r["year"] for r in history]
        count, total = history[0]["item_count"], history[0]["total"]
        samples = [_labels(conn, r["id"]) for r in history]
        fixed = dict(
            id=uuid4().hex, subject=subject, mode=mode, structure=structure,
            year=year, years=years, count=count, total=total, k=k,
            label_version=RULE, method=METHOD,
            input_revisions=[r["revision"] for r in history],
            annual=[dict(year=y, chapters=a, topics=b, types=c)
                    for y, (a, b, c) in zip(years, samples, strict=True)],
            baseline=_blueprint(samples, k, total, count, weighted=False),
            candidate=_blueprint(samples, k, total, count, weighted=True),
            frozen_at=time.time(),
        )
        conn.execute(
            """INSERT INTO paper_backtests(id,subject,mode,year,structure,frozen,frozen_at)
               VALUES(?,?,?,?,?,?,?)""",
            (fixed["id"], subject, mode, year, structure,
             json.dumps(fixed, ensure_ascii=False), fixed["frozen_at"]),
        )
        return dict(fixed, result=None)


def _metrics(blueprint, labels, total):
    actual, topics, types = labels
    chapters = set(blueprint["chapters"]) | set(actual)
    absolute = sum(abs(actual[c] - blueprint["chapters"].get(c, 0)) for c in chapters)
    covered = sum(topics[name] for name in blueprint["topics"])
    return dict(mae=absolute / len(chapters), coverage=covered / total,
                type_delta={name: blueprint["types"].get(name, 0) - types[name]
                            for name in sorted(set(blueprint["types"]) | set(types))})


def evaluate(store: PaperStore, plan_id):
    with store.transaction(write=True) as conn:
        _setup(conn)
        row = conn.execute("SELECT * FROM paper_backtests WHERE id=?", (plan_id,)).fetchone()
        if not row:
            raise LookupError("请先冻结计划。")
        plan = _unpack(row)
        if not _visible(conn, plan):
            raise ReviewConflict("目标年或历史输入已封存，暂不能读取此回测。")
        if plan["result"] is not None:
            return plan
        # 独立事务中的已提交计划是读取目标年标签的前提。
        target = conn.execute("""
            SELECT id,revision,structure,total,item_count FROM papers
            WHERE subject=? AND mode=? AND year=? AND sealed=0 AND item_count>0
        """, (plan["subject"], plan["mode"], plan["year"])).fetchone()
        if not target:
            raise LookupError("尚未录入开放的目标年试卷，冻结计划已保留。")
        if (target["structure"], target["total"], target["item_count"]) != (
            plan["structure"], plan["total"], plan["count"]
        ):
            raise ValueError("目标年与冻结结构、总分或题量不一致，请分段研究。")
        labels = _labels(conn, target["id"])
        result = dict(
            actual=labels[0], actual_types=labels[2], target_revision=target["revision"],
            baseline=_metrics(plan["baseline"], labels, plan["total"]),
            candidate=_metrics(plan["candidate"], labels, plan["total"]),
            evaluated_at=time.time(),
        )
        conn.execute("UPDATE paper_backtests SET evaluated=? WHERE id=? AND evaluated IS NULL",
                     (json.dumps(result, ensure_ascii=False), plan_id))
        return dict(plan, result=result)
