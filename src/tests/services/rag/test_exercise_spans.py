"""原创小样例，严格限定本地当前索引，不需要外部模型。"""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from llama_index.core.schema import NodeWithScore, TextNode
from llama_index.core.storage.docstore import SimpleDocumentStore
import pymupdf

from deeptutor.services.rag.pipelines.llamaindex.current_evidence import (
    bind_source_versions,
    current_hits,
)
from deeptutor.services.rag.pipelines.llamaindex.exercise_lookup import collect_exercises
from deeptutor.services.rag.pipelines.llamaindex.exercise_spans import exercise_intent
from deeptutor.services.rag.source_pages import build_pdf_documents
from deeptutor.services.rag.answer_evidence import verified_answer


class ExerciseSpanTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.kb = Path(home.name)
        self.raw = self.kb / "raw"
        self.raw.mkdir()
        self.source = self.raw / "book.txt"
        self.source.write_bytes(b"chapter")

    def hit(self, text, index=None, source=None, **meta):
        if index is not None:
            meta["page_index"] = index
        node = TextNode(text=text, metadata={"file_path": str(source or self.source), **meta})
        bind_source_versions([node], self.raw)
        return NodeWithScore(node=node, score=1.0)

    def select(self, hits, query="例题3.4", keys=None, top_k=5):
        return current_hits(hits, self.raw, self.kb, query, top_k, keys)[0]

    def test_unmarked_continuation_figure_formula_and_next_exercise(self):
        hits = [
            self.hit("上一题解答\n例题 3.4 已知曲线 y=x 与", 0),
            self.hit("直线 y=3 围成如图所示的区域。\n图3.4 区域\n∫ x dx", 1),
            self.hit("【解析】由交点可得 x=3。\n例题3.5 另一题", 2),
        ]
        result = self.select(hits[::-1], "例题3.4 的配图、公式和解析")
        self.assertEqual([h.node.metadata["page_index"] for h in result], [0, 1, 2])
        self.assertTrue(result[1].node.metadata["requires_page_review"])
        self.assertIn("∫ x dx", result[1].node.text)
        self.assertEqual(result[2].node.text, "【解析】由交点可得 x=3。")
        self.assertNotIn("上一题", result[0].node.text)
        self.assertEqual(self.select(hits, "例题3.5")[0].node.text, "例题3.5 另一题")
        self.assertEqual(self.select(hits, "例题3.6"), [])
        self.assertIn("例题3.5", hits[2].node.text)

    def test_unmarked_fee_condition_and_boundary(self):
        stem = self.hit("例题3.4 每件货品售价 15 元，购买 4 件。问实际需要支付多少元？", 0)
        for prefix in ("", "其中，"):
            fee = self.hit(prefix + "配送方另外收取运费 9 元。\n例题3.5 另一单加收 80 元。", 1)
            result = self.select([fee, stem], "例题3.4 需要支付多少元？")
            self.assertEqual(len(result), 2)
            self.assertIn("9 元", result[1].node.text)
            self.assertNotIn("80 元", result[1].node.text)
            self.assertFalse(any(h.node.metadata.get("exercise_incomplete") for h in result))
        for line in ("例题3.5 另外收取20元。", "第二章 新案例", "附录 运费另外收取20元。",
                     "每台风机转速为 30 转。"):
            self.assertEqual(self.select([stem, self.hit(line, 1)]), [stem])

    def test_unmarked_arithmetic_and_formula_reference(self):
        stem = self.hit("例题3.4 有 11 本书，拿走 5 本。剩多少本？", 0)
        expression = self.hit("11 - 5 = 6（本）。", 1)
        self.assertEqual(self.select([expression, stem]), [stem, expression])
        self.assertEqual(self.select([stem, self.hit("56 × 9 = 504", 1)]), [stem])
        stem = self.hit("例题3.4 用公式 3.9 计算速度。", 0)
        formula = self.hit("公式 3.9 速度 v = s/t。", 1)
        self.assertEqual(self.select([stem, formula]), [stem, formula])
        diagram = self.hit("图 3.4 轨迹。", 1)
        eq = self.hit("公式 3.9 速度 v = s/t。", 2)
        self.assertEqual([x.node.text for x in self.select([stem, diagram, eq])],
                         [stem.node.text, diagram.node.text, eq.node.text])

    def test_quantity_and_credit_continuations(self):
        for first, second in [
            ("每箱放置9个杯子，共装多少个？", "工厂装满十二箱杯子。"),
            ("每位参观者门票15元，求总金额。", "本场共有36人参观。"),
            ("每份售价30元，订购四份。实际需付多少钱？", "本次订单自动抵扣6元。"),
        ]:
            stem = self.hit("例题3.4 " + first, 0)
            cont = self.hit(second, 1)
            following = self.hit("例题3.5 另收5元。", 2)
            self.assertEqual(self.select([following, stem, cont], "求例题3.4的结果"), [stem, cont])
        stem = self.hit("例题3.4 每一箱放置9个杯子，共装几只？", 0)
        for other in ["第二章 有8箱瓷器。", "例题3.5 已装满八箱。", "无关商品共8箱。"]:
            result = self.select([stem, self.hit(other, 1)], "请算一下例题3.4")
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0].node.metadata["missing_reason"], "quantity")

    def test_unavailable_multiplier_even_when_next_page_marks_the_gap(self):
        for first, continuation in [
            ("每车放9袋，求共运多少袋。", "题目没有给出车数。"),
            ("按每位21元收费，到场人数仍不明确，求总价。", None),
            ("每盒含八支铅笔，共售多少支？", None),
        ]:
            stem = self.hit("例题3.4 " + first, 0)
            hits = [stem, self.hit(continuation, 1)] if continuation else [stem]
            for question in ["求例题3.4的最终数值", "例题3.4结果是多少", "算一算例题3.4"]:
                result = self.select(hits, question)
                self.assertEqual(len(result), len(hits))
                self.assertTrue(all(h.node.metadata.get("exercise_incomplete") for h in result))

    def test_declarative_question_preserves_optional_discount(self):
        stem = self.hit("例题3.4 单价为18元，购买两份。请问结算金额。", 0)
        fee = self.hit("会员可抵扣3元。", 1)
        self.assertEqual(self.select([stem, fee]), [stem, fee])
        result = self.select([stem, fee], "计算例题3.4的金额")
        self.assertEqual([h.node.text for h in result], [stem.node.text, fee.node.text])
        self.assertTrue(all(h.node.metadata["missing_reason"] == "optional_discount" for h in result))
        confirmed = self.hit("会员可抵扣3元。本次已经使用优惠券。", 1)
        self.assertEqual(self.select([stem, confirmed], "计算例题3.4的金额"), [stem, confirmed])

    def test_solving_is_not_the_same_as_reading_a_problem(self):
        for body,expected in (("每组消耗 6 颗纽扣，问总共用几颗？", "quantity"),
                              ("两站距离为 70 千米，速度尚未给出。", "input"),
                              ("每份售价 8 元，会员享受优惠。求实际总金额。", "discount")):
            stem = self.hit("例题3.4 " + body, 0)
            self.assertEqual(self.select([stem], "查找例题3.4的题干"), [stem])
            for ask in ("结果是多少", "实际需要多少时间", "怎么计算", "求解", "的答案是什么"):
                with self.subTest(ask=ask, body=body):
                    meta = self.select([stem], "例题3.4" + ask)[0].node.metadata
                    self.assertTrue(meta["exercise_incomplete"])
                    self.assertEqual(meta["missing_reason"], expected)
                    result = verified_answer({"provider": "llamaindex", "content": body, "sources": [meta]})
                    self.assertEqual(result["error_type"], "insufficient_evidence")
                    self.assertFalse(result["sources"])
                    self.assertNotIn(body, result["answer"])
            self.assertNotIn("exercise_incomplete", stem.node.metadata)
        for body in ("每组消耗6颗纽扣，八组总共用几颗？", "每件20元，买4件，享受优惠打八折。",
                     "距离为70千米，时速35千米，需多久？"):
            stem = self.hit("例题3.4 " + body, 0)
            self.assertEqual(self.select([stem], "例题3.4的结果是多少"), [stem])

    def test_figure_number_does_not_supply_pixels(self):
        for status in ("unknown", "present"):
            hit = self.hit("例题3.4 依据图 3.4 确定线路。", 0, visual_status=status)
            for query in ("例题3.4的配图", "例题3.4怎么做"):
                meta = self.select([hit], query)[0].node.metadata
                self.assertTrue(meta["requires_page_review"])
                self.assertEqual(bool(meta.get("exercise_incomplete")), status != "present")
            self.assertFalse(self.select([hit])[0].node.metadata.get("exercise_incomplete"))

    def test_indexed_neighbor_recovered_when_only_stem_scored(self):
        from deeptutor.services.rag.pipelines.llamaindex import storage
        from deeptutor.services.rag.pipelines.llamaindex.ingestion import build_sentence_splitter

        source = self.raw / "三页讲义.pdf"
        with pymupdf.open() as pdf:
            for i in range(3):
                page = pdf.new_page()
                page.insert_text((50, 60), f"Example {i}")
                if i == 1:
                    page.draw_line((50, 70), (110, 130))
            pdf.save(source)
        blocks = [
            {"type": "text", "text": "例题3.4 图示直线满足", "page_idx": 0},
            {"type": "equation", "text": "y=3x+2", "page_idx": 1},
            {"type": "image", "image_caption": ["图3.4 斜线"], "page_idx": 1},
            {"type": "text", "text": "解：斜率为 3。\n例题3.5 求面积", "page_idx": 2},
        ]
        docs = build_pdf_documents(
            source,
            SimpleNamespace(blocks=blocks, parser_signature="local", engine="test", markdown=""),
            self.kb,
        )
        nodes = build_sentence_splitter(chunk_size=512, chunk_overlap=16).get_nodes_from_documents(docs)
        self.assertEqual(len(nodes), 3)
        shadow = nodes[1].model_copy(update={
            "id_": "shadow",
            "text": "同内容异名副本不得跨路径取证",
            "metadata": {**nodes[1].metadata, "document_key": "other.pdf"},
        })
        store = SimpleDocumentStore()
        store.add_documents([*nodes, shadow])
        store.persist(str(self.kb / "docstore.json"))
        with patch.object(storage, "_cached_index", return_value=SimpleNamespace(docstore=store)):
            result = self.select([NodeWithScore(node=nodes[0], score=1.0)], keys=[source.name])
        self.assertEqual([h.node.metadata["page_index"] for h in result], [0, 1, 2])
        self.assertEqual([h.node.metadata["document_key"] for h in result], [source.name] * 3)
        self.assertEqual(result[1].node.text, "y=3x+2\n\n图3.4 斜线")
        self.assertTrue(result[1].node.metadata["requires_page_review"])
        self.assertEqual(result[2].node.text, "解：斜率为 3。")

    def test_numbered_solution_on_same_page_after_other_problems(self):
        hit = self.hit("第7题 条件甲\n第8题 条件乙\n答案与解析\n解析7：甲\n解析8：乙", 0)
        result = self.select([hit], "第7题")
        self.assertEqual(result[0].node.text, "第7题 条件甲\n\n解析7：甲")
        self.assertEqual(self.select([hit], "第9题"), [])

    def test_continuation_with_backward_reference_without_number(self):
        stem = self.hit("例题3.4 星桥电机每秒转五圈。", 0)
        continuation = self.hit("星桥电机按照上一页规则继续运行两秒。\n所以共十圈。", 1)
        # 另一题也引用上页，题号优先于续页线索。
        unrelated = self.hit("例题3.5 根据上页数据求速度。", 2)
        self.assertEqual(self.select([continuation, unrelated, stem]), [stem, continuation])
        self.assertEqual(self.select([stem, self.hit("上页索引见附录。", 1)]), [stem])


    def test_unlocated_plain_text_keeps_exact_fragment_only(self):
        hit = self.hit("例题3.4 质点速度为 5")
        result = self.select([self.hit("试求下一题"), hit])
        self.assertEqual(result, [hit])
        self.assertNotIn("page_index", result[0].node.metadata)

    def test_discontinuity_missing_answer_and_cutoff_are_visible(self):
        stem = self.hit("例题3.4 已知数列如下：", 0)
        answer = self.hit("解析3.4：由递推式可得。", 2)
        scan = self.hit("错误的占位正文", 1, page_status="needs_ocr")
        result = self.select([stem, answer, scan])
        self.assertEqual(len(result), 2)
        self.assertTrue(all(h.node.metadata["exercise_incomplete"] for h in result))
        self.assertTrue(self.select([answer], "解析3.4")[0].node.metadata["exercise_incomplete"])
        self.assertFalse(self.select([answer]))
        self.assertTrue(self.select([stem], "例题3.4 的解析")[0].node.metadata["exercise_incomplete"])
        short = self.select([stem, self.hit("x=1。", 1)], top_k=1)
        self.assertTrue(short[0].node.metadata["exercise_incomplete"])

    def test_alias_scope_mixed_versions_and_duplicate_number(self):
        source = self.raw / "other.txt"
        source.write_bytes(b"different book")
        old = self.hit("例题3.4 旧题", 0)
        self.source.write_bytes(b"corrected chapter")
        current = self.hit("例题3.4 现题", 0)
        foreign = self.hit("例题3.4 别本", 0, source)
        self.assertEqual(self.select([old, current, foreign]), [])
        self.assertEqual(self.select([old, current, foreign], keys=["book.txt"]), [current])
        self.assertEqual(self.select([current, self.hit("例题3.4 重号", 1)]), [])
        self.assertEqual(self.select([current, self.hit("解析3.4：他书", 1, source)]), [current])

    def test_next_section_reference_and_false_number_do_not_match(self):
        a = self.hit("例题3.4 由条件可得结论。", 0)
        self.assertEqual(self.select([a, self.hit("第四章 解析几何\nx=5。", 1)]), [a])
        self.assertFalse(self.select([self.hit("请参见例题3.4的图", 0)]))
        self.assertFalse(self.select([self.hit("例题3.40 相似题号", 0)]))
        self.assertEqual(exercise_intent("请用例题3.4的图解释"), ("例题", "3.4"))
        for q in ("图3.4 是什么", "解释第4章", "举例1个", "比例2.3", "请举例 2 种", "公式3.4"):
            self.assertIsNone(exercise_intent(q), q)

    def test_explicit_missing_components_do_not_pass_as_complete(self):
        single = self.hit("例题3.4 求极值。", 0)
        for q in ("例题3.4 的配图", "例题3.4 的公式", "例题3.4 的解析"):
            with self.subTest(q=q):
                self.assertTrue(self.select([single], q)[0].node.metadata["exercise_incomplete"])
        self.assertNotIn("exercise_incomplete", single.node.metadata)

    def test_section_exercise_keeps_referenced_figure_and_detached_answers(self):
        blocks = [
            {"type": "text", "text": "习题", "page_idx": 0},
            {"type": "text", "text": "3-4 利用图7.2求极值。", "page_idx": 0},
            {"type": "image", "image_caption": ["图7.2 波形"], "page_idx": 1},
            {"type": "equation", "text": "f(x)=x²", "page_idx": 1},
            {"type": "text", "text": "3-5 下一题", "page_idx": 1},
            {"type": "text", "text": "答案与解析", "page_idx": 2},
            {"type": "text", "text": "解析3-4 取 x=0。\n解析3-5 另解", "page_idx": 2},
        ]
        first, second = collect_exercises(blocks)
        self.assertEqual(first.pages, {1, 2, 3})
        self.assertTrue(first.images)
        self.assertEqual(first.page_parts[2], ["图7.2 波形", "f(x)=x²"])
        self.assertEqual(first.page_parts[3], ["解析3-4 取 x=0。"])
        self.assertEqual(second.page_parts[3], ["解析3-5 另解"])
