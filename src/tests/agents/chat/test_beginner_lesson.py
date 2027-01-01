from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import pymupdf

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.pipeline import EvidenceUnavailable
from tests.api.study_legacy import capture
from deeptutor.services.rag.beginner_lesson import parse_lesson, read_pages, TEXT_REQUEST
from deeptutor.services.rag.visual_assets import _sha256_file


class BeginnerLessonTests(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "lesson.pdf"
        with pymupdf.open() as doc:
            for text in ["OUTSIDE1", "FIRST", "", "NEXT", "SECRET"]:
                page = doc.new_page()
                if text:
                    page.insert_text((30, 60), text)
            doc.save(self.file)
        self.digest = _sha256_file(self.file)
        self.doc = dict(kb_name="notes", source_path=self.file.name, source_hash=self.digest)
        self.message = "【初学讲解】请把这份 PDF 第 2 至 4 页连起来讲清楚。"
        self.ctx = SimpleNamespace(metadata=dict(kb_document_scope=self.doc, **parse_lesson(self.message)),
                                   knowledge_bases=["notes"], user_message=self.message, attachments=[])
        self.pipe = object.__new__(AgenticChatPipeline)
        self.pipe.event_source, self.pipe.event_stage = "chat", "responding"
        self.pipe._coexisting_rag_kbs = lambda _: ["notes"]
        self.stream = SimpleNamespace(sources=AsyncMock())

    def test_boundaries(self):
        for bounds in [(0, 2), (4, 1), (1, 5), (3, 3), (1, 9), (4, 6)]:
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                read_pages(self.file, self.digest, bounds)
        with self.assertRaises(ValueError):
            read_pages(self.file, "0" * 64, (2, 4))
        with patch("deeptutor.services.rag.reader_selection._page_lines", return_value=[{"text": "X" * 3001}]):
            with self.assertRaisesRegex(ValueError, "6000"):
                read_pages(self.file, self.digest, (1, 2))

    def test_natural_pdf_requests(self):
        from deeptutor.services.rag.beginner_lesson import reading_request, overview

        self.assertEqual(reading_request("帮我总结一下这份课件", None), {"study_overview": True})
        self.assertEqual(reading_request("第 2 到第 4 页讲了什么？", None), {"study_lesson_pages": (2, 4)})
        self.assertEqual(reading_request("这页难懂（当前阅读 PDF 第 2 页）", None), {"study_lesson_pages": (2, 2)})
        self.assertFalse(reading_request("总结这段话", {"kind": "text"}))
        self.assertFalse(reading_request("总结你刚才的回答", None))
        self.assertFalse(reading_request("进程有3页，页号怎么分？", None))
        self.assertFalse(reading_request("死锁和饥饿有什么区别？", None))
        with self.assertRaises(ValueError):
            overview(self.file, "0" * 64)
        self.assertEqual(overview(self.file, self.digest), [(1, "OUTSI…")])

    def test_requests_and_memory(self):
        self.assertEqual(parse_lesson("【初学讲解】请通俗讲解这份 PDF 第 3 页。"), {"study_lesson_pages": (3, 3)})
        self.assertEqual(parse_lesson(TEXT_REQUEST), {"study_lesson_text": True})
        self.assertEqual(parse_lesson("请分析" + self.message), {})
        conn = Mock()
        for text in (self.message, TEXT_REQUEST):
            capture(conn, 1, 2, None, text, "chat", {"turn_id": "id", "request_snapshot": {}}, 0)
        conn.execute.assert_not_called()

    async def test_side_chat_uses_visible_parent_and_keeps_quote(self):
        import base64
        from deeptutor.services.session.side_passage import resolve_passage
        from deeptutor.services.material_access import MaterialDenied

        snapshot = {"materialUnresolved": False, "materialSources": []}
        user = {"id": 1, "role": "user", "content": "讨论调度", "metadata": {"request_snapshot": snapshot}}
        path = [user, {"id": 2, "role": "assistant", "parent_message_id": 1,
                       "content": "以短作业优先为例。这里需要等待。"}]
        store = SimpleNamespace(
            get_messages_for_context=AsyncMock(side_effect=lambda sid, leaf: path if sid == "main" else []),
            get_messages_for_sources=AsyncMock(side_effect=lambda sid: path if sid == "main" else []),
        )
        ctx = dict(parent_session_id="main", quoted_message_id=2, source_message_id=2)
        record = {"type": "quote", "base64": base64.b64encode("这里需要等待。".encode()).decode()}
        anchor, docs, text, ids = await resolve_passage(store, ctx, [record], "child")
        self.assertEqual(anchor, ["main", "2"])
        self.assertFalse(docs or ids)
        self.assertEqual(text, "这里需要等待。")
        self.assertIn("讨论调度", str(ctx["conversation_messages"]))
        self.assertIn("短作业优先", str(ctx["conversation_messages"]))
        with self.assertRaises(MaterialDenied):
            await resolve_passage(store, dict(ctx, quoted_message_id=8), [record], "child")
        with self.assertRaises(MaterialDenied):
            await resolve_passage(store, ctx, [{"type": "quote", "base64": "YWJj"}], "child")
        with self.assertRaises(MaterialDenied):
            await resolve_passage(store, ctx, [record], "main")

    async def test_seed(self):
        self.assertEqual(self.pipe._compose_enabled_tools(self.ctx), [])
        with patch("deeptutor.agents.loop.kb_access._one_file", return_value={"only": self.file}):
            seed = await self.pipe._retrieve_kb_seed_block(self.ctx, self.stream)
        self.assertLess(seed.index("FIRST"), seed.index("NEXT"))
        self.assertIn("无可读文字", seed)
        for private in ("OUTSIDE", "SECRET"):
            self.assertNotIn(private, seed)
        sources = self.stream.sources.await_args.args[0]
        self.assertEqual([s["source_ref"]["page_index"] for s in sources], [1, 2, 3])
        self.assertNotIn("FIRST", str(sources))

    async def test_no_fallback(self):
        with patch("deeptutor.agents.loop.kb_access._one_file", return_value={}):
            with self.assertRaises(EvidenceUnavailable):
                await self.pipe._retrieve_kb_seed_block(self.ctx, self.stream)
        self.stream.sources.assert_not_called()

    async def test_paragraph(self):
        self.ctx.user_message = TEXT_REQUEST
        self.doc["selection"] = {"kind": "text", "page": 2, "start": 0, "end": 5}
        self.ctx.metadata = dict(kb_document_scope=self.doc, kb_selection_text="FIRST", **parse_lesson(TEXT_REQUEST))
        seed = await self.pipe._retrieve_kb_seed_block(self.ctx, self.stream)
        self.assertIn("FIRST", seed)
        self.assertNotIn("NEXT", seed)
        self.assertEqual(self.stream.sources.await_args.args[0][0]["reader_selection"]["page"], 2)
