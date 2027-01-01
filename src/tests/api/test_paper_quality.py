"""新增卷次、分档数学卷、薄弱项和历史样本的黑盒回归。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import papers
from deeptutor.services.practice.diagnostics import DiagnosticStore
from deeptutor.services.practice.paper_diagrams import diagram
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


class PaperQualityTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.store = SQLiteSessionStore(Path(tmp) / "test.db")
        self.enterContext(patch.object(papers, "get_sqlite_session_store", lambda: self.store))
        app = FastAPI()
        app.include_router(papers.router)
        self.web = self.enterContext(TestClient(app))

    def post(self, path, code=200, **values):
        result = self.web.post("/papers" + path, json=values)
        self.assertEqual(result.status_code, code, result.text[:180])
        return result.json()

    def test_select_full_paper_from_question_memory(self):
        from deeptutor.services.practice import paper_compose
        from deeptutor.services.practice.question_memory import profile

        sid = self.store._create_session_sync()["id"]
        config = dict(subject="408", year=2027, focus="full408", basic=40, applied=7)
        def ask(text):
            self.store._add_message_sync(sid, "user", text, "chat",
                metadata={"turn_id": uuid4().hex, "request_snapshot": {}})

        ask("GBN超时后为什么要重传所有帧？")
        ask("我还是没懂")
        ask("我总是把页号和页内偏移量算错")
        ask("我不懂贝叶斯公式")
        ask("什么是快表？")
        with patch("deeptutor.services.practice.question_memory.profile", side_effect=AssertionError):
            self.assertNotIn("coverage", self.post("/compose", **config))
        # Force the first candidate to lack GBN and the next one to contain it.
        samples = [paper_compose.standard_408(2027, idx) for idx in range(18)]
        without = next(r for r in samples if "GBN" not in r["draft"]["items"][-1]["topic"])
        with_arq = next(r for r in samples if "GBN" in r["draft"]["items"][-1]["topic"])
        with patch.object(paper_compose, "compose", side_effect=[without, with_arq]):
            result = self.post("/compose", **config, prefer_questions=True)
        self.assertEqual(result["coverage"], {"considered": 2, "matched": 2})
        self.assertIn("GBN", result["draft"]["items"][-1]["topic"])
        self.assertEqual(len(result["draft"]["items"]), 47)
        self.assertNotIn("我还是没懂", str(result))
        self.assertNotIn("coverage", result["draft"])
        self.post("/save", **result["draft"])
        result = self.post("/compose", **config, edition=2, prefer_questions=True)
        self.assertEqual(result["comparison"]["count"], 1)
        self.assertEqual(result["coverage"]["considered"], 2)
        self.assertEqual(sum(q["points"] for q in result["draft"]["items"]), 150)
        self.assertEqual(result["coverage"]["matched"], 1 + int("GBN" in result["draft"]["items"][-1]["topic"]))
        for item in profile(self.store.db_path, "")["topics"]:
            if item["subject"] == "408":
                profile(self.store.db_path, "", {"action":"resolve", **item})
        result = self.post("/compose", **config, edition=2, prefer_questions=True)
        self.assertEqual(result["coverage"], {"considered": 0, "matched": 0})

    def test_math_preference_keeps_subject_and_does_not_fabricate_coverage(self):
        sid = self.store._create_session_sync()["id"]
        self.store._add_message_sync(sid, "user", "我还是不懂贝叶斯公式", "chat",
            metadata={"turn_id": uuid4().hex, "request_snapshot": {}})
        for subject in ("math1", "math2"):
            result = self.post("/compose", subject=subject, year=2027, focus="fullmath",
                               basic=16, applied=6, prefer_questions=True)
            self.assertEqual(result["coverage"]["considered"], 1)
            topics = {q["topic"] for q in result["draft"]["items"]}
            self.assertEqual(result["coverage"]["matched"], int("贝叶斯公式" in topics))
            if subject == "math2":
                self.assertNotIn("贝叶斯公式", topics)
            self.assertEqual(sum(q["points"] for q in result["draft"]["items"]), 150)
        self.post("/compose", subject="math1", year=2027, focus="integral", basic=2,
                  applied=1, prefer_questions=True, code=422)

    def test_match_the_actual_prompt_not_just_the_chapter(self):
        from deeptutor.services.practice.paper_compose import standard_408
        from deeptutor.services.practice.paper_focus import covered_topics, select_paper

        def labels(paper):
            return set().union(*(covered_topics(row) for row in paper["draft"]["items"]))

        plain = standard_408(2027, 0, "standard")
        arq = standard_408(2027, 8, "standard")
        self.assertIn("SR 窗口", labels(plain))
        self.assertNotIn("SR 窗口", labels(arq))
        self.assertIn("海明码的校验组定位", labels(arq))
        for name in ("TCP 累计确认号", "哈夫曼编码", "最短路径", "最小生成树"):
            self.assertIn(name, labels(plain))
        basic = standard_408(2027, 0, "basic")
        self.assertNotIn("最小生成树", labels(basic))
        self.assertIn("最短路径", labels(basic))
        other = dict(topic="数据链路层", question="如何进行差错检测？\nA. 选择重传 窗口 序号")
        self.assertNotIn("SR 窗口", covered_topics(other))
        topics = [dict(subject="408", topic="SR 窗口", status="mistake"),
                  dict(subject="408", topic="海明码的校验组定位", status="confused")]
        pick = select_paper(arq, lambda: plain, topics)
        self.assertIs(pick, plain)
        self.assertEqual(pick["coverage"], {"considered": 2, "matched": 1})

    def test_chat_wording_is_usable_in_full_papers(self):
        from deeptutor.services.practice.paper_compose import standard_408, standard_math
        from deeptutor.services.practice.paper_focus import select_paper
        from deeptutor.services.practice.question_signals import extract_signal

        def choose(paper, texts):
            options = []
            for text in texts:
                entry = extract_signal(text)
                self.assertIsNotNone(entry, text)
                self.assertEqual(entry["kind"], "confused", text)
                options.append(dict(entry, status=entry["kind"]))
            return select_paper(paper, lambda: paper, options)["coverage"]

        for level in ("basic", "standard", "challenge"):
            self.assertEqual(choose(standard_408(2027, 0, level), [
                "我不会算SR的发送窗口", "TCP累计确认号我没看懂", "我不知道IPv4分片怎么计算",
                "我不理解线性探测", "FIFO缺页我不会算", "信号量阻塞了几个进程我还是没懂",
            ]), {"considered": 6, "matched": 6})
            texts = ["我不知道怎么交换积分次序", "我还是不理解隐函数求导", "不放回抽样我还是不会"]
            coverage = choose(standard_math("math2", 2027, 3, level), texts)
            self.assertEqual(coverage, {"considered": 3, "matched": 2 if level == "standard" else 1})

    def test_priority_applies_before_the_eight_topic_limit(self):
        from deeptutor.services.practice.paper_focus import select_paper

        def draft(label):
            return dict(complete=True, draft=dict(subject="408", structure="full408",
                                                items=[dict(topic=label)]))

        rows = [dict(topic=str(i), subject="408", status="repeated", priority=1) for i in range(9)]
        rows.append(dict(topic="SR 窗口", subject="408", status="mistake", priority=5))
        rows.append(dict(topic="外部碎片", subject="408", status="resolved", priority=0))
        result = select_paper(draft("0"), lambda: draft("SR 窗口"), rows)
        self.assertEqual(result["coverage"], {"considered": 8, "matched": 1})
        self.assertEqual(result["draft"]["items"][0]["topic"], "SR 窗口")
        self.assertNotIn("priority", str(result))

    def test_area_volume_and_integral_order_are_separate(self):
        from deeptutor.services.practice.paper_focus import covered_topics
        from deeptutor.services.practice.paper_compose import standard_math

        cases = {
            "basic": {"定积分与几何面积", "旋转体体积"},
            "standard": {"二重积分", "交换积分次序"},
            "challenge": {"二重积分"},
        }
        for subject in ("math1", "math2"):
            for level, expected in cases.items():
                item = standard_math(subject, 2027, 31, level)["draft"]["items"][17]
                self.assertEqual(covered_topics(item), {"平面区域与积分"} | expected)

    def test_public_outlines_are_individually_sealable(self):
        years = self.web.get("/papers").json()["public_years"]
        self.assertEqual(years, list(range(2009, 2016)))
        for year in years:
            url = f"/papers/public-408?year={year}"
            draft = self.web.get(url).json()
            self.assertEqual(year, draft["year"])
            self.assertEqual(len(draft["items"]), 47)
            self.assertEqual(sum(q["points"] for q in draft["items"]), 150)
            self.post("/seal", subject="408", year=year, mode="real", sealed=True)
            self.assertEqual(self.web.get(url).status_code, 409)
        self.post("/seal", 422, subject="408", year=2014, edition=2, mode="real", sealed=True)

    def test_recent_same_structure_reduces_repeats_and_never_reads_hidden_papers(self):
        from deeptutor.services.practice import papers as store_module
        from deeptutor.services.practice.paper_compose import _stem, standard_math

        first = standard_math("math1", 2027, 9)["draft"]
        visible = self.post("/save", **first)
        hidden = self.post("/save", **dict(first, year=2024))
        self.post("/seal", subject="math1", mode="sample", year=2024,
                  sealed=True, id=hidden["id"], revision=1)
        self.post("/save", **dict(first, subject="math2", year=2025))
        self.post("/save", **dict(first, mode="real", year=2026))
        self.post("/save", **dict(first, year=2023, structure="previous-template"))
        with (patch.object(store_module, "_detail", wraps=store_module._detail) as read,
              patch("deeptutor.services.practice.paper_compose.secrets.randbits",
                    side_effect=[9, 20, 30, 40, 50])):
            generated = self.post("/compose", subject="math1", year=2027, edition=2,
                                  focus="fullmath", basic=16, applied=6)
        self.assertEqual([call.args[1] for call in read.call_args_list], [visible["id"]])
        self.assertTrue(generated["complete"])
        before = {_stem(q["question"]) for q in first["items"]}
        after = generated["draft"]["items"]
        kept = sum(_stem(q["question"]) in before for q in after)
        self.assertEqual(generated["comparison"], {"count": 1, "repeated": kept})
        self.assertLess(kept, len(first["items"]))
        self.assertEqual([q["topic"] for q in after], [q["topic"] for q in first["items"]])
        self.assertEqual(_stem("示例\nA. 甲\nB. 乙"),_stem("示例\nA. 乙\nB. 甲"))

    def test_repeat_limit_and_late_seal(self):
        from deeptutor.services.practice import paper_compose
        from deeptutor.services.practice.papers import PaperStore
        from deeptutor.services.practice.storage import ReviewConflict

        config = dict(subject="408", year=2027, focus="full408", basic=40, applied=7)
        store = PaperStore(self.store.db_path)
        first = paper_compose.standard_408(2027, 31)
        papers_by_year = {}
        for year in range(2021, 2026):
            papers_by_year[year] = store.save(**dict(first["draft"], year=year))
        with patch.object(paper_compose, "compose", return_value=first):
            out = paper_compose.compose_fresh(store, **config)
            self.assertEqual(out["comparison"], {"count": 3, "repeated": 47})
        def concurrent(*, change, **kwargs):
            if change:
                item = papers_by_year[2025]
                store.seal(subject="408", year=2025, mode="sample", id=item["id"], revision=1, sealed=True)
            return first
        calls = iter([False, True, False, False, False])
        with patch.object(paper_compose, "compose", side_effect=lambda **kw:concurrent(change=next(calls), **kw)):
            with self.assertRaises(ReviewConflict):
                paper_compose.compose_fresh(store, **config)

    def test_math_structures_choices_and_figures(self):
        for subject in ("math1", "math2"):
            for level in ("basic", "standard", "challenge"):
                result = self.post("/compose", subject=subject, year=2027, focus="fullmath",
                                   basic=16, applied=6, difficulty=level)
                self.assertTrue(result["complete"])
                questions = result["draft"]["items"]
                self.assertEqual(len(questions), 22)
                self.assertEqual(sum(q["points"] for q in questions), 150)
                self.assertEqual([q["kind"] for q in questions],
                                 ["选择题"] * 10 + ["填空题"] * 6 + ["解答题"] * 6)
                self.assertTrue(all(q["answer"] and q["explanation"] for q in questions))
                self.assertTrue(any(diagram(q["question"]) for q in questions))

    def test_edition_grades_seals_and_disputed_records(self):
        values = dict(subject="math2", year=2027, focus="fullmath", basic=16, applied=6)
        saved = []
        for edition in (1, 2, 3):
            candidate = self.post("/compose", edition=edition, **values)["draft"]
            paper = self.post("/save", **candidate)
            saved.append(paper)
            self.assertEqual(paper.get("edition", 1), edition)
            self.post("/compose", 409, edition=edition, **values)
            marks = [q["points"] for q in paper["items"]]
            marks[0] = None if edition == 3 else edition
            self.post("/" + paper["id"] + "/scores", scores=marks, revision=1, attempt_id=uuid4().hex)
        def scores():
            url = "/papers/" + saved[0]["id"] + "/scores?revision=1"
            return [r["earned"] for r in self.web.get(url).json()["comparable"]]
        self.assertEqual(scores(), [147, 146])
        other = saved[1]
        self.post("/seal", id=other["id"], revision=1, edition=2, year=2027,
                  subject="math2", mode="sample", sealed=True)
        self.assertEqual(scores(), [146])
        self.assertEqual(self.web.get("/papers/" + other["id"]).status_code, 409)

    def test_reinforcement_requires_independent_evidence_in_current_workspace(self):
        spec = dict(subject="408", year=2027, focus="adaptive", basic=3, applied=1)
        self.post("/compose", 422, **spec)
        db = DiagnosticStore(self.store.db_path)
        def act(action, **kw):
            command = dict(action=action, request_id=uuid4().hex, **kw)
            return db.view(command=command)["current"]
        for independent in (False, True):
            run = act("start", lesson="paging")
            act("answer", run_id=run["run_id"], revision=run["revision"],
                independent=independent, answer="0")
            if not independent:
                self.post("/compose", 422, **spec)
        response = self.post("/compose", **spec)
        self.assertTrue(response["complete"])
        first, _, third, last = response["draft"]["items"]
        self.assertEqual(first["topic"], third["topic"])
        self.assertEqual(first["chapter"], last["chapter"])
        self.assertNotEqual(first["question"], third["question"])
        self.store = SQLiteSessionStore(self.store.db_path.with_name("another.db"))
        self.post("/compose", 422, **spec)
