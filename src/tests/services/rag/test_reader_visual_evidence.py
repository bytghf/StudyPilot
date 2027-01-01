"""仅使用原创片段核对划选、普通单题和原页核对协议。"""

from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.services.rag.answer_evidence import EvidenceUnavailable, MISSING_NOTICES
from deeptutor.services.rag.pipelines.llamaindex.quiz_lookup import collect_questions, select_question


GRAPH = "网络拓扑如下图所示，请计算从 A 到 D 的最短路径。"
TABLE = "各进程的到达时间和服务时间见下表。求平均周转时间。"
PAGES = "每页大小为 1 KB，页表见下表。求逻辑地址 1350 对应的物理地址。"


class TextSelectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        config = SimpleNamespace(binding="openai", model="offline", base_url="http://localhost")
        with patch("deeptutor.agents.loop.pipeline.get_llm_config", return_value=config):
            self.pipe = AgenticChatPipeline(language="zh")
        self.pipe._coexisting_rag_kbs = lambda context: ["book"]
        self.pipe._execute_tool_call = AsyncMock(side_effect=AssertionError("不得检索其他内容"))
        self.stream = AsyncMock()

    async def seed(self, query, text, *, region=False):
        selection = {"kind": "text", "page": 2, "start": 3, "end": 3 + len(text)}
        if region:
            selection = {"kind": "region", "page": 2, "rect": [0.1, 0.2, 0.6, 0.7]}
        doc = dict(kb_name="book", source_path="复习/甲.pdf", source_hash="a" * 64, selection=selection)
        context = SimpleNamespace(
            knowledge_bases=["book"], user_message=query,
            attachments=[SimpleNamespace(type="image", base64="abc")] if region else [],
            metadata=dict(kb_document_scope=doc, kb_selection_text=text),
        )
        return await self.pipe._retrieve_kb_seed_block(context, self.stream)

    async def test_missing_evidence_only_returns_selected_page(self):
        for query, text, reason in (
            ("请计算从 A 到 D 的最短路径", GRAPH, "figure"),
            ("图中从 A 到 B 的距离是多少？", "网络连接关系", "figure"),
            ("求图中最短路径", "边权以毫秒计。", "figure"),
            ("请计算", "由图可得连通情况。", "figure"),
            ("计算剩余时间", "如图，已知时刻 t=4，请计算剩余时间。", "figure"),
            ("根据下表计算平均等待时间", "各进程优先级相同。", "table"),
            ("图中拓扑有几条边？", "网络连接关系", "figure"),
            ("求平均周转时间", TABLE, "table"),
            ("请计算物理地址", PAGES, "page_table"),
            ("解答这道题", PAGES + "页号1对应页框4，存在位为0。", "page_fault"),
        ):
            with self.subTest(query=query):
                with self.assertRaises(EvidenceUnavailable) as caught:
                    await self.seed(query, text)
                self.assertEqual(str(caught.exception), MISSING_NOTICES[reason])
                self.assertEqual(caught.exception.review_pages, {
                    "kb_name": "book", "document_key": "复习/甲.pdf",
                    "source_digest": "a" * 64, "page_indices": [1],
                })
        self.stream.sources.assert_not_awaited()
        self.pipe._execute_tool_call.assert_not_awaited()

    async def test_text_and_supplementary_data_remain_usable(self):
        for query, text in (
            ("只翻译题干", GRAPH), ("解释什么是最短路径", GRAPH),
            ("如何根据页表计算物理地址？", PAGES), ("求页内偏移", PAGES),
            ("讲解这句话的含义", TABLE), ("计算图论中树的边数", "图论中的树有 n 个顶点。"),
            ("求值", "利用如下表达式计算。"),
            ("计算有向图中节点的入度之和", "已知总边数等于 m。"),
            ("计算圆面积", "如图，半径为3。"),
            ("求最短路径", GRAPH + "A→B=2，B→D=3，A→D=8。"),
            ("AB=2，BD=3，AD=8。求最短路径", GRAPH),
            ("计算平均周转时间", TABLE + "\n进程 到达 服务\nP1 0 3\nP2 1 4"),
            ("求物理地址", PAGES + "页号1对应页框4。"),
        ):
            with self.subTest(query=query):
                self.assertIn(text, await self.seed(query, text))
        self.pipe._execute_tool_call.assert_not_awaited()

    async def test_region_is_not_mistaken_for_text(self):
        self.assertIn("框选图片", await self.seed("求图中最短路径", "已框选", region=True))
        self.stream.sources.assert_awaited_once()


class ScopedQuizTests(unittest.TestCase):
    def test_table_and_figure_in_numbered_questions(self):
        items = collect_questions({2: f"四、计算题\n1. {TABLE}\n2. 图中拓扑有几条边？"})
        for query, expected in (("请解答计算题第1题", "table"), ("计算题第2题", "figure"),
                                ("请翻译计算题第1题", None), ("摘录计算题第2题题面", None)):
            with self.subTest(query=query):
                self.assertEqual(select_question(query, items, None)[2], expected)
