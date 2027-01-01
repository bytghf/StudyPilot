"""组装原创专题纸卷。只接受通过独立算法复核的新题。"""

from __future__ import annotations

from itertools import cycle
import re
import secrets

from .diagnostic_lessons import LESSONS, make_question
from .paper_verify import verify_original
from .papers import SUBJECTS, _key


LEVELS = {"basic": "基础", "standard": "标准", "challenge": "提高"}


def _check_packet(items, pattern):
    if len(items) != len(pattern) or len({r["question"].strip() for r in items}) != len(items):
        return False
    for item, (kind, points) in zip(items, pattern):
        if item["kind"] != kind or item["points"] != points:
            return False
        if not all(item[k].strip() for k in ("question", "answer", "explanation", "topic")):
            return False
        if kind == "选择题":
            choices = re.findall(r"^([A-D])[.．、]\s*(.+)$", item["question"], flags=re.M)
            if [ch for ch, _ in choices] != list("ABCD") or item["answer"] not in list("ABCD"):
                return False
            if len({"".join(c.split()) for _, c in choices}) < 4:
                return False
    return True


def standard_math(subject, year, seed, difficulty="standard"):
    from . import exam_algebra, exam_calculus, exam_probability

    if subject not in ("math1", "math2") or difficulty not in LEVELS:
        raise ValueError("请核对数学卷种与难度。")
    _key(subject, year, "sample")
    parts = [("高等数学", exam_calculus, 96 if subject == "math1" else 123),
             ("线性代数", exam_algebra, 27)]
    if subject == "math1":
        parts.append(("概率论与数理统计", exam_probability, 27))
    order = {"选择题": 0, "填空题": 1, "解答题": 2}
    pattern = [("选择题",5)]*10 + [("填空题",5)]*6 + [("解答题",10)] + [("解答题",12)]*5
    chosen = []
    for chapter, bank, points in parts:
        for offset in range(4):
            try:
                rows = bank.build(seed + offset, subject, difficulty)
                if sum(r["points"] for r in rows) != points:
                    continue
                chosen.extend(dict(row, chapter=chapter, page=1) for row in rows)
                break
            except (ValueError, ArithmeticError):
                continue
    chosen.sort(key=lambda r:order.get(r["kind"],99))
    items = [dict(row,number=str(i)) for i,row in enumerate(chosen,1)]
    title = f"{SUBJECTS[subject]} · {LEVELS[difficulty]}模拟卷（{year}）"
    draft = dict(subject=subject,year=year,mode="sample",title=title,
                 structure=subject+"-10+6+6-v1",items=items)
    return dict(complete=_check_packet(items,pattern), verified=len(items), requested=22, draft=draft)


def _weak_steps(profile, choices):
    result = []
    for lesson in profile or ():
        key = lesson["id"]
        if key not in choices:
            continue
        for skill, stat in lesson["stats"].items():
            # 只借助提示的作答不会成为判弱依据。
            if stat["status"] != "需补练" or not stat["independent"]:
                continue
            result.append((stat["correct"]/stat["independent"],key,skill))
    return [(key, skill) for _,key,skill in sorted(result)]


def standard_408(year, seed, difficulty="standard"):
    """按公开的 2010 年 408 分值结构组装四科原创题，不读取真题正文。"""
    from . import exam_co, exam_ds, exam_net, exam_os

    _key("408", year, "sample")
    parts = [
        ("数据结构", exam_ds, 11, [10, 13]),
        ("计算机组成原理", exam_co, 11, [11, 12]),
        ("操作系统", exam_os, 10, [7, 8]),
        ("计算机网络", exam_net, 8, [9]),
    ]
    selected = []
    for chapter, module, n, marks in parts:
        for attempt in range(3):
            try:
                rows = module.build(seed + attempt)
            except ValueError:
                continue
            if [r["kind"] for r in rows] != ["选择题"] * n + ["综合题"] * len(marks):
                continue
            if [r["points"] for r in rows] != [2] * n + marks:
                continue
            if any(not r["explanation"].strip() or not r["answer"].strip() for r in rows):
                continue
            if any(r["answer"] not in list("ABCD") or
                   not all(letter + "." in r["question"] for letter in "ABCD") for r in rows[:n]):
                continue
            if len(set(r["question"] for r in rows)) != len(rows):
                continue
            selected.extend(dict(r, chapter=chapter, page=1) for r in rows)
            break
    selected.sort(key=lambda item: item["kind"] != "选择题")
    items = [dict(item, number=str(i)) for i,item in enumerate(selected,1)]
    if len(items) == 47:
        from .exam_variants import diversify
        items = diversify(items, seed, difficulty)
    pattern = [("选择题", 2)] * 40 + [("综合题", p) for p in [10,13,11,12,7,8,9]]
    complete = _check_packet(items, pattern)
    draft = dict(subject="408", year=year, mode="sample", title=f"408 · 四科{LEVELS[difficulty]}模拟卷（{year}）",
                 structure="408-40+7-v1", items=items)
    return dict(complete=complete, verified=len(items), requested=47, draft=draft)



def _stem(question):
    # 保留数字、数学符号和大小写。选项重排不能将同一题干伪装成新题。
    stem = re.split(r"\n\s*A[.．、]", question, maxsplit=1)[0].strip()
    return " ".join((stem or question).split())


def _recent(store, draft):
    from .papers import _detail

    seen, refs = set(), []
    with store.transaction() as db:
        # 先按当前工作区、来源、结构和可见性筛选元数据。真题与封存卷不读正文。
        rows = db.execute(
            """SELECT id,revision FROM papers
               WHERE subject=? AND structure=? AND sealed=0 AND item_count>0
               AND (mode='sample' OR mode LIKE 'sample:%')
               ORDER BY updated_at DESC,rowid DESC LIMIT 3""",
            (draft["subject"], draft["structure"]),
        ).fetchall()
        for row in rows:
            paper = _detail(db, row["id"])
            refs.append((row["id"], row["revision"]))
            seen.update(_stem(q["question"]) for q in paper["items"])
    return seen, refs


def compose_fresh(store, *, question_topics=None, **options):
    """在同一难度、分值和考点内替换近期重复题干；整题连同验算结果一起替换。"""
    result = compose(**options)
    if not result["complete"] or options["focus"] not in ("full408", "fullmath"):
        return result
    if question_topics is not None:
        from .paper_focus import covered_topics, select_paper

        result = select_paper(result, lambda: compose(**options), question_topics)
    draft = result["draft"]
    seen, refs = _recent(store, draft)
    if not refs:
        return result
    items = draft["items"]
    pattern = [(item["kind"], item["points"]) for item in items]
    repeated = {i for i, item in enumerate(items) if _stem(item["question"]) in seen}
    occupied = {_stem(item["question"]) for item in items}
    for _ in range(4):
        if not repeated:
            break
        candidate = compose(**options)
        if not candidate["complete"] or candidate["draft"]["structure"] != draft["structure"]:
            continue
        for i in sorted(repeated):
            other = candidate["draft"]["items"][i]
            if any(items[i][key] != other[key]
                   for key in ("number", "points", "kind", "chapter", "topic")):
                continue
            if question_topics and covered_topics(items[i]) != covered_topics(other):
                continue
            stem = _stem(other["question"])
            if stem not in seen and stem not in occupied:
                items[i] = other
                occupied.add(stem)
                repeated.remove(i)
    result["complete"] = _check_packet(items, pattern)
    for paper_id, revision in refs:
        store.check_version(paper_id, revision)
    result["comparison"] = {"count": len(refs), "repeated": len(repeated)}
    return result


def compose(*, subject, year, focus, basic, applied, difficulty="standard", profile=None):
    _key(subject, year, "sample")
    if difficulty not in LEVELS:
        raise ValueError("请选择支持的难度。")
    if focus == "fullmath":
        if (basic, applied) != (16, 6):
            raise ValueError("数学整卷为十道选择、六道填空与六道解答题。")
        return standard_math(subject, year, secrets.randbits(46), difficulty)
    if focus == "full408":
        if subject != "408" or (basic, applied) != (40, 7):
            raise ValueError("408 四科卷固定为 40 道单选和 7 道综合题。")
        return standard_408(year, secrets.randbits(46), difficulty)
    choices = ["paging", "arq"] if subject == "408" else ["integral"]
    if focus not in ("mixed", "adaptive"):
        if focus not in choices:
            raise ValueError("选择的专题不属于当前卷种。")
        choices = [focus]
    if not (0 <= basic <= 40 and 0 <= applied <= 15 and 0 < basic * 2 + applied * 10 <= 150):
        raise ValueError("请设置题量，整卷分值应在 1 到 150 之间。")
    foundations = [(key, list(LESSONS[key]["skills"])[i]) for i in range(3) for key in choices]
    tasks = [(next_skill, False) for _, next_skill in zip(range(basic), cycle(foundations))]
    tasks.extend(((choices[i % len(choices)], "apply"), True) for i in range(applied))
    weak = _weak_steps(profile, choices) if focus == "adaptive" else []
    if focus == "adaptive" and not weak:
        raise ValueError("本学科还没有独立作答后待补练的知识点。可先到学情档案做诊断，或改选专题。")
    if weak:
        weak_basic = [(l, k) for l, k in weak if k != "apply"]
        if weak_basic:
            for i in range(0, basic, 2):
                tasks[i] = (weak_basic[(i // 2) % len(weak_basic)], False)
        for i in range(applied):
            tasks[basic+i] = ((weak[i % len(weak)][0], "apply"),True)
        if not weak_basic and not applied:
            raise ValueError("当前需要巩固综合应用，请至少设置一道计算题。")
    used, items = set(), []
    start = secrets.randbits(46)
    for idx, ((lesson, skill), combined) in enumerate(tasks):
        phase = "variant" if combined else "diagnostic"
        for offset in range(100):
            q = make_question(lesson, skill, phase, start + idx * 127 + offset)
            if q["prompt"] in used or not verify_original(lesson, skill, q["prompt"], q["answer"]):
                continue
            used.add(q["prompt"])
            items.append(dict(
                number=str(len(items)+1), kind="计算题" if combined else "填空题",
                points=10 if combined else 2, chapter=LESSONS[lesson]["title"],
                topic=LESSONS[lesson]["skills"][skill],
                question=q["prompt"] + "\n" + q["format"], answer=q["answer"],
                explanation=q["explanation"], page=1,
            ))
            break
        else:
            break
    complete = len(items) == len(tasks)
    title = f"{SUBJECTS[subject]} · 原创专题模拟卷（{year}）"
    if weak:
        title = f"{SUBJECTS[subject]} · 薄弱点强化（{year}）"
    draft = dict(subject=subject, year=year, mode="sample", title=title,
                 structure=f"专题练习 {focus} {basic}+{applied} v1", items=items)
    return dict(complete=complete, verified=len(items), requested=len(tasks), draft=draft)
