"""冻结计划、年度隔离、章分计算与独立验算的定向回归。"""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import papers
from deeptutor.services.practice import paper_backtest as bt
from deeptutor.services.practice.paper_compose import compose
from deeptutor.services.practice.papers import PaperStore
from deeptutor.services.practice.storage import ReviewConflict
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


class BacktestTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.session = SQLiteSessionStore(Path(folder.name) / "exam.db")
        self.store = PaperStore(self.session.db_path)
        self.config = dict(subject="408", year=2020, mode="real", structure="A", k=1)
        self.a = self.save(2018, 120)
        self.b = self.save(2019, 40)

    def save(self, year, a, **overrides):
        items = [dict(number=str(i+1), kind="计算题", points=points, chapter=chapter,
                      topic=chapter+"专题", question="原创题", answer="1", explanation="步骤", page=1)
                 for i, (points, chapter) in enumerate([(a,"甲"),(150-a,"乙")])]
        return self.store.save(**{**self.config_without_k(), "year":year, "items":items,
                                  "title":"原创测试", **overrides})

    def config_without_k(self):
        return {key: value for key,value in self.config.items() if key!="k"}

    def toggle(self, paper, sealed):
        args = {k:paper[k] for k in ("id","mode","subject","revision","year")}
        return self.store.seal(**args, sealed=sealed)

    def test_frozen_inputs_only_and_chapter_arithmetic(self):
        self.save(2016, 60, subject="math1")
        self.save(2017, 55, mode="sample")
        self.save(2015, 90, structure="B")
        self.toggle(self.save(2014, 80), True)
        self.save(2021, 40)
        target = self.save(2020, 60)
        with patch.object(bt, "_labels", wraps=bt._labels) as spy:
            plan = bt.freeze(self.store, **self.config)
            self.assertEqual([x.args[1] for x in spy.call_args_list], [self.a["id"], self.b["id"]])
            self.assertEqual(plan["years"], [2018,2019])
            self.assertEqual(plan["baseline"]["chapters"], {"甲":80, "乙":70})
            self.assertEqual(plan["candidate"]["chapters"], {"甲":66.5, "乙":83.5})
            self.assertEqual(len(plan["candidate"]["topics"]),1)
            self.assertEqual(sum(plan["candidate"]["types"].values()),2)
            self.assertIsNone(plan["result"])
            result = bt.evaluate(self.store,plan["id"])["result"]
            self.assertEqual(spy.call_args.args[1],target["id"])
        self.assertEqual(result["baseline"]["mae"],20)
        self.assertEqual(result["candidate"]["mae"],6.5)
        self.assertAlmostEqual(result["baseline"]["coverage"],.4)
        self.assertAlmostEqual(result["candidate"]["coverage"],.6)
        self.assertEqual(result["candidate"]["type_delta"],{"计算题":0})

    def test_plan_and_first_evaluation_are_immutable(self):
        plan = bt.freeze(self.store, **self.config)
        with self.assertRaises(LookupError):
            bt.evaluate(self.store, plan["id"])
        target = self.save(2020, 60)
        with self.assertRaises(ReviewConflict):
            bt.freeze(self.store, **{**self.config, "k":2})
        self.save(2019,110,id=self.b["id"],revision=1)
        self.assertEqual(bt.freeze(self.store, **self.config),plan)
        target["items"][0]["answer"]="篡改答案"
        self.save(2020,60,id=target["id"],revision=1,items=target["items"])
        self.assertEqual(bt.freeze(self.store, **self.config),plan)
        report = bt.evaluate(self.store, plan["id"])
        self.save(2020,45,id=target["id"],revision=2)
        self.assertEqual(bt.evaluate(self.store, plan["id"]),report)
        self.assertEqual(bt.list_plans(PaperStore(self.session.db_path))["plans"],[report])

    def test_resealing_hides_reports_and_blocks_access(self):
        target = self.toggle(self.save(2020,60),True)
        with self.assertRaises(ReviewConflict):
            bt.freeze(self.store, **self.config)
        self.toggle(target,False)
        plan=bt.freeze(self.store, **self.config)
        self.toggle(self.a,True)
        self.assertEqual(bt.list_plans(self.store)["plans"],[])
        with self.assertRaises(ReviewConflict):
            bt.evaluate(self.store,plan["id"])

    def test_api_round_trip(self):
        self.save(2020,75)
        app=FastAPI()
        app.include_router(papers.router)
        with patch.object(papers,"get_sqlite_session_store",lambda:self.session),TestClient(app) as web:
            path="/papers/backtests"
            r=web.post(path+"/freeze",json=self.config)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(web.get(path).json()["plans"],[r.json()])
            result=web.post(path+"/"+r.json()["id"]+"/evaluate")
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["result"]["baseline"]["mae"],5)
            self.assertIn("no-store",result.headers["cache-control"])

    def test_mismatch_and_bad_k_rejected(self):
        with self.assertRaises(ValueError):
            bt.freeze(self.store, **{**self.config,"k":3})
        self.save(2020,60,structure="B")
        plan=bt.freeze(self.store, **self.config)
        with self.assertRaises(ValueError):
            bt.evaluate(self.store,plan["id"])

    def test_composition_complete_or_unpublished(self):
        for subject in ("408","math1","math2"):
            result=compose(subject=subject,year=2020,focus="mixed",basic=40,applied=7)
            self.assertEqual(result["verified"],47,subject)
            items=result["draft"]["items"]
            self.assertEqual(sum(r["points"] for r in items),150)
            self.assertEqual(len({r["question"] for r in items}),47)
        with patch("deeptutor.services.practice.paper_compose.verify_original",return_value=False):
            result=compose(subject="408",year=2020,focus="mixed",basic=1,applied=1)
            self.assertFalse(result["complete"])
            self.assertEqual(result["draft"]["items"],[])
        with self.assertRaises(ValueError):
            compose(subject="math1",year=2020,focus="paging",basic=1,applied=1)


if __name__ == "__main__":
    unittest.main()
