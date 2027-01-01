"""离线检查资料范围、证据完整性和恢复保护。"""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from pydantic import ValidationError

from deeptutor.agents.loop.kb_scope import document_scope
from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.pipeline import KB_SEED_CHARS_PER_KB
from deeptutor.core.turn_request import TurnRequest
from deeptutor.services.rag.answer_evidence import (
    MISSING_NOTICES,
    TOO_LONG,
    UNAVAILABLE,
    UNVERIFIED,
    EvidenceUnavailable,
    verified_answer,
)
from deeptutor.services.rag.index_versioning import resolve_storage_dir_for_rebuild
from deeptutor.services.rag.pipelines.llamaindex.evidence_quality import select_passages
from deeptutor.services.rag.upload_snapshot import archive_interrupted_uploads


class EvidencePolicyTests(unittest.TestCase):
    def test_scope_is_optional_but_not_nullable(self):
        bare = TurnRequest(content="你好").to_payload()
        self.assertNotIn("kb_document_scope", bare)
        self.assertEqual(TurnRequest(**bare).to_payload(), bare)
        with self.assertRaises(ValidationError):
            TurnRequest(content="你好", kb_document_scope=None)

    def test_file_filter_needs_mounted_kb_and_version(self):
        scope = {"kb_name": "book", "source_path": "section/a.pdf", "source_hash": "a" * 64}
        payload = dict(knowledge_bases=["book"], content="仅使用《section/a.pdf》作答")
        cmd = TurnRequest(**payload, kb_document_scope=scope)
        self.assertEqual(cmd.to_payload()["kb_document_scope"], scope)
        for changes in ({"kb_name": "other"}, {"source_hash": ""}, {"source_path": "../a.pdf"},
                        {"source_path": "b.pdf"}, {"source_path": "/a.pdf"}, {"unrelated": True}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                TurnRequest(**payload, kb_document_scope={**scope, **changes})

    def test_importance_of_exclusion_at_end(self):
        def ask(text):
            return document_scope(SimpleNamespace(user_message=text, knowledge_bases=["book"]))
        self.assertEqual(ask("依据 fern.pdf 作答，不要使用其他文件。").path, "fern.pdf")
        self.assertEqual(ask("以《甲.pdf》为准，请勿参考其它资料。").path, "甲.pdf")
        for q in ("不要用其他材料", "依据 a.pdf 和 b.pdf，不要使用其他文件", "只用../a.pdf"):
            self.assertFalse(ask(q).admitted(["book"]))

    def test_explicit_terms_and_word_boundaries(self):
        def hit(text):
            return SimpleNamespace(node=SimpleNamespace(text=text))
        a = hit("计数器通过 ARP 解析下一跳的链路地址。")
        b = hit("RARP 和 ARP6")
        self.assertEqual(select_passages("什么是ARP？", [b, a]), [a])
        self.assertEqual(select_passages("仅使用甲.pdf 解释下一跳地址。", [b, a]), [a])
        self.assertEqual(select_passages("请介绍龙舟摆渡仪的作用。", [a, b]), [])
        cover = hit("网络章节\n例题3.1 默认路由与网关。")
        self.assertEqual(select_passages(
            "仅使用网络章节.pdf 请介绍龙舟摆渡仪的作用。", [cover], storage_dir=Path(".")
        ), [])

    def test_verbatim_search_does_not_use_semantic_substitution(self):
        row = SimpleNamespace(node=SimpleNamespace(text="例题3.4 斑鹭合批每车装有17件。"))
        self.assertEqual(select_passages("查找原句“斑鹭合批每车装有18件”", [row]), [])
        self.assertEqual(select_passages("逐字查找“斑鹭合批”和“18件”", [row]), [])
        self.assertEqual(select_passages("查找原句“斑鹭合批每车装有17件”", [row]), [row])

    def test_no_citations_for_unavailable_partial_or_ambiguous_results(self):
        good = dict(provider="llamaindex", sources=[{"page": 1}], content="正文")
        self.assertIs(verified_answer(good), good)
        for variant in (dict(sources=[]), dict(content=""), dict(needs_reindex=True),
                        dict(error_type="failed"), dict(exercise_status=[{"status": "ambiguous"}]),
                        dict(sources=[{"exercise_incomplete": True}])):
            with self.subTest(variant=variant):
                result = verified_answer({**good, **variant})
                self.assertTrue(result["error_type"])
                self.assertEqual(result["sources"], [])
                self.assertNotIn("正文", result["answer"])
        flagged = verified_answer({**good, "sources": [{"requires_page_review": True}]})
        self.assertIn("原页待核对", flagged["content"])


class SeedTests(unittest.IsolatedAsyncioTestCase):
    async def test_stale_or_long_question_stops_before_model_and_sources(self):
        from deeptutor.core.context import UnifiedContext

        for variant, expected in [
            (dict(success=True, metadata={"provider": "llamaindex",
                                         "content": "长" * (KB_SEED_CHARS_PER_KB + 1)},
                  sources=[dict(kb_name="book", page=1)]), TOO_LONG),
            (dict(success=False, metadata={"provider": "llamaindex", "needs_reindex": True}), UNAVAILABLE),
            (dict(success=False, metadata={"provider": "llamaindex", "error_type": "insufficient_evidence",
                  "evidence_status": "incomplete", "missing_reason": "figure"}), MISSING_NOTICES["figure"]),
            (dict(success=False, metadata={"provider": "llamaindex", "error_type": "insufficient_evidence",
                  "evidence_status": "incomplete", "missing_reason": "任意文本"}), UNVERIFIED),
        ]:
            config = SimpleNamespace(binding="openai", model="offline-test", base_url="http://localhost")
            with patch("deeptutor.agents.loop.pipeline.get_llm_config", return_value=config):
                pipe = AgenticChatPipeline(language="zh")
            pipe._execute_tool_call = AsyncMock(return_value=variant)
            pipe._coexisting_rag_kbs = lambda context: ["book"]
            context = UnifiedContext(session_id="a", knowledge_bases=["book"], user_message="例题2.1")
            stream = AsyncMock()
            with self.assertRaisesRegex(EvidenceUnavailable, expected):
                await pipe._retrieve_kb_seed_block(context, stream)
            stream.sources.assert_not_awaited()


class RecoveryTests(unittest.TestCase):
    def test_collision_does_not_overwrite_existing_file(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "version-1"
            path.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                resolve_storage_dir_for_rebuild(root, None)
            self.assertEqual(path.read_bytes(), b"keep")

    def test_unverified_backups_and_conflicting_destinations_stay_in_place(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / ".upload-abc"
            (root / "raw").mkdir()
            (stage / "previous").mkdir(parents=True)
            (root / "raw/a.txt").write_bytes(b"new")
            backup = stage / "previous/a.txt"
            backup.write_bytes(b"different")
            digest = hashlib.sha256(b"new").hexdigest()
            manifest = dict(schema=1, staging=stage.name, files=[
                dict(key="a.txt", incoming=digest, previous=hashlib.sha256(b"old").hexdigest())
            ])
            (stage / ".recovery.json").write_text(json.dumps(manifest), encoding="utf8")
            docs = [SimpleNamespace(metadata=dict(source_digest=digest, document_key="a.txt"))]
            self.assertEqual(archive_interrupted_uploads(root, docs), 0)
            self.assertEqual(backup.read_bytes(), b"different")
            backup.write_bytes(b"old")
            self.assertEqual(archive_interrupted_uploads(root, []), 0)
            target = root / ".recovery/upload-abc"
            target.mkdir(parents=True)
            self.assertEqual(archive_interrupted_uploads(root, docs), 0)
            self.assertEqual(backup.read_bytes(), b"old")
