"""单文件范围、服务端绑定和中英文查词使用同一组离线反例。"""

from collections import namedtuple
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from deeptutor.agents.loop.kb_scope import DocumentScope, document_scope
from deeptutor.services.rag.pipelines.llamaindex.evidence_quality import select_passages
from deeptutor.services.session.material_context import collect_documents


def scope(text, libraries=("course",), **metadata):
    return document_scope(SimpleNamespace(
        user_message=text, knowledge_bases=libraries, metadata=metadata,
    ))


class SingleDocumentLanguageTests(TestCase):
    def test_equivalent_requests(self):
        selected = dict(kb_name="course", source_path="fern.pdf", source_hash="a" * 64)
        for text in (
            "请把回答范围限制在《fern.pdf》这一个文件内，说明标记。",
            "《fern.pdf》是唯一依据，请解释标记。",
            "请只根据 fern.pdf 回答，解释标记。",
            "只从《fern.pdf》取材，说明标记。",
            "《fern.pdf》之外的文件一概排除，说明标记。",
            "仅使用《fern.pdf》说明标记。",
            "依据 fern.pdf 作答，不要使用其他文件。",
            "除了 fern.pdf 以外，其他资料一律不要参考。",
            "除《fern.pdf》外的文件全都排除。",
            "请将《fern.pdf》作为唯一的参考资料。",
            "这一次请把资料限定为文件：fern.pdf",
            "唯一来源是 fern.pdf，请说明标识。",
        ):
            with self.subTest(text=text):
                self.assertEqual(scope(text), DocumentScope("course", "fern.pdf"))
                self.assertEqual(
                    scope(text, kb_document_scope=selected),
                    DocumentScope("course", "fern.pdf", "a"*64),
                )

    def test_exact_paths_and_ambiguous_materials(self):
        for name in ("doc/资料 (2).PDF", "myfern.pdf", "fern-2.pdf", "依据说明.pdf"):
            text = f"《{name}》为唯一依据，请解释标记。"
            self.assertEqual(scope(text).path, name)
            self.assertFalse(scope(text, ("a", "b")).admitted(["a", "b"]))
            other = dict(kb_name="course", source_path="fern.pdf", source_hash="a"*64)
            self.assertFalse(scope(text, kb_document_scope=other).admitted(["course"]))
        self.assertIsNone(scope("请比较《甲.pdf》和《乙.pdf》的内容。"))
        self.assertIsNone(scope("仅用一句话介绍分页。"))

    def test_sole_reference_with_owner(self):
        for question in (
            "《acorn.pdf》是本题唯一参考文献，请说明标记。",
            "本次问题的唯一参考文献为《acorn.pdf》。",
            "把《acorn.pdf》作为此次答复的唯一依据。",
            "《acorn.pdf》是这道题唯一的参考来源。",
        ):
            with self.subTest(question=question):
                self.assertEqual(scope(question), DocumentScope("course", "acorn.pdf"))
        for question in (
            "《acorn.pdf》并非本题唯一参考文献。",
            "《acorn.pdf》不是此次答复的唯一依据。",
            "本次问题的唯一参考文献不是《acorn.pdf》。",
            "《acorn.pdf》是本题唯一参考文献，另请参考《b.pdf》。",
        ):
            with self.subTest(question=question):
                self.assertEqual(scope(question), DocumentScope("", ""))

    def test_exclusions_never_select_the_excluded_file_or_widen(self):
        for text in (
            "只用《甲.pdf》和《乙.pdf》",
            "请不要使用《甲.pdf》",
            "别参考《甲.pdf》",
            "请排除《甲.pdf》",
            "只用《甲.pdf》以外的文件。",
            "《甲.pdf》除外，请查其余文档。",
            "《甲.pdf》之外的资料均可使用。",
            "《甲.pdf》是唯一依据，另用乙.pdf校核。",
            "《../甲.pdf》之外的文件全部排除。",
            "请把范围限制在《甲.pdf.bak》",
            "只看《甲.pdf备份》",
            "只用《甲.pdf》，请排除《甲.pdf》。",
        ):
            with self.subTest(text=text):
                self.assertEqual(scope(text), DocumentScope("", ""))

    def test_selection_reaches_automatic_search_and_tool(self):
        payload = dict(knowledge_bases=["course"], content="《资料.md》之外的文件一概排除。")
        source = namedtuple("Version", "filename sha256")("资料.md", "b"*64)
        # 测试替身只提供当前文件的唯一版本，不访问正式知识库。
        with patch("deeptutor.services.session.material_context._documents") as docs:
            docs.return_value = {source: None}
            _, check, metadata = collect_documents(payload, chat=True)
            docs.assert_called_once_with(["course"], DocumentScope("course", "资料.md"))
            self.assertTrue(check())
        bound = scope(payload["content"], **metadata)
        args = {}
        bound.bind("rag", args, ["course"])
        self.assertEqual(args["source_hash"], source.sha256)
        self.assertEqual(args["source_path"], "资料.md")
        args["source_path"] = "other.md"
        bound.bind("rag", args, ["course"])
        self.assertEqual(args["_attached_kb_names"], [])

    def test_explicit_word_support_for_translated_marker(self):
        def node(text):
            return SimpleNamespace(node=SimpleNamespace(text=text))

        tag = node("Collector calibration tag SITE123.")
        literal = node("标记：A")
        unrelated = [node(x) for x in ("stage", "retag", "tagged", "a_label", "marker4", "维护计划")]
        query = "《fern.pdf》是唯一依据，请解释标记。"
        self.assertEqual(select_passages(query, unrelated + [literal, tag]), [literal, tag])
        self.assertEqual(select_passages(query, unrelated), [])
        self.assertEqual(select_passages("请解释网关。", [tag]), [])
        self.assertEqual(select_passages("逐字查找“标记”", [tag]), [])
