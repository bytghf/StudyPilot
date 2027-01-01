"""离线检查文件范围，从不读取个人资料或发出网络请求。"""

from types import SimpleNamespace
from unittest import TestCase

from deeptutor.agents.loop.kb_scope import DocumentScope, document_scope


def scope(text="", selected=("notes",), **metadata):
    return document_scope(SimpleNamespace(
        knowledge_bases=selected, user_message=text, metadata=metadata
    ))


class ChatDocumentScopeTests(TestCase):
    def test_regular_question_keeps_attachment_list(self):
        self.assertIsNone(scope("网络章节.pdf 和数学讲义.pdf 有何区别？"))
        self.assertIsNone(scope("只用三句话解释默认网关"))

    def test_single_explicit_document(self):
        for question in (
            "仅使用网络章节.pdf 解释下一跳地址。",
            "请只参考《网络章节.pdf》",
            "请只能根据文件：网络章节.pdf 回答",
            "仅限《网络章节.pdf》",
            "Use only `网络章节.pdf` for this question",
        ):
            with self.subTest(question=question):
                self.assertEqual(scope(question), DocumentScope("notes", "网络章节.pdf"))
        self.assertEqual(scope("仅使用资料说明.pdf").path, "资料说明.pdf")
        self.assertEqual(scope("只查阅 讲义/数学 (2).pdf").path, "讲义/数学 (2).pdf")

    def test_absent_or_ambiguous_library(self):
        for names in [[], ["notes", "other"]]:
            self.assertEqual(scope("仅使用网络章节.pdf", names).admitted(names), [])

    def test_structured_scope_narrows_without_adding(self):
        selected = {"kb_name": "other", "source_path": "docs/math.pdf", "source_hash": "a"*64}
        current = scope(kb_document_scope=selected)
        self.assertEqual(current.admitted(["notes"]), [])
        self.assertEqual(current.admitted(["notes", "other"]), ["other"])
        self.assertFalse(scope("仅使用物理.pdf", kb_document_scope=selected).admitted(["other"]))

    def test_reject_invalid_or_conflicting_scope(self):
        for bad in [None, [], {}, {"source_path": 4}, {"source_path": "a", "source_hash":"-"}]:
            self.assertFalse(scope(kb_document_scope=bad).admitted(["notes"]))
        self.assertFalse(scope("只使用a.pdf，仅使用b.pdf").admitted(["notes"]))

    def test_turn_constraints_bound_to_tools(self):
        target = DocumentScope("notes", "a.pdf", "a"*64)
        for tool, requested in [
            ("rag", dict(source_path="b.pdf")),
            ("rag", dict(source_hash="b"*64)),
            ("knowledge_frontier", {}),
            ("kb_files", {}),
        ]:
            args = {"_attached_kb_names": ["other"], **requested}
            target.bind(tool, args, ["notes"])
            self.assertEqual(args["_attached_kb_names"], [])
        args = {"_attached_kb_names": ["other"]}
        target.bind("rag", args, ["notes"])
        self.assertEqual(args, dict(
            _attached_kb_names=["notes"], source_path="a.pdf", source_hash="a"*64
        ))
