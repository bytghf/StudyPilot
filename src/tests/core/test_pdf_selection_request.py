"""阅读器只提交选区位置。无选区时维持旧版单文件请求格式。"""

import unittest

from pydantic import ValidationError

from deeptutor.core.turn_request import TurnRequest


BOOK = {"kb_name": "course", "source_path": "课件.pdf", "source_hash": "7" * 64}
TEXT = {"kind": "text", "page": 2, "start": 3, "end": 9}
REGION = {"kind": "region", "page": 1, "rect": [0, 0.2, 0.33, 1]}


def turn(doc, **options):
    return TurnRequest(content="请解释", knowledge_bases=["course", "other"],
                       kb_document_scope=doc, **options)


class PdfSelectionRequestTest(unittest.TestCase):
    def test_existing_requests_remain_unchanged(self):
        request = turn(BOOK)
        self.assertEqual(request.model_dump()["kb_document_scope"], BOOK)
        self.assertEqual(request.knowledge_bases, ["course"])

    def test_selection_round_trip(self):
        for value in (TEXT, REGION):
            doc = {**BOOK, "selection": value}
            saved = turn(doc).model_dump_json(exclude_unset=True)
            restored = TurnRequest.model_validate_json(saved)
            self.assertEqual(restored.kb_document_scope.model_dump(), doc)

    def test_reject_invalid_scope(self):
        for selection in (
            None, {}, {**TEXT, "text": "额外资料"}, {**TEXT, "page": True},
            {**TEXT, "page": 0}, {**TEXT, "end": 3}, {**TEXT, "end": 3004},
            {**REGION, "rect": [0, 0, 0, 1]}, {**REGION, "rect": [0, 0, 1, 2]},
            {**REGION, "rect": [0, 0, True, 1]}, {**REGION, "rect": [0, 0, float("nan"), 1]},
        ):
            with self.subTest(selection=selection), self.assertRaises(ValidationError):
                turn({**BOOK, "selection": selection})

    def test_other_context_must_be_removed(self):
        for options in ({"history_references": ["session"]}, {"capability": "research"},
                        {"reading_material_id": "abc"}, {"answer_by": "partner:sample"}):
            with self.subTest(options=options), self.assertRaises(ValidationError):
                turn({**BOOK, "selection": TEXT}, **options)
