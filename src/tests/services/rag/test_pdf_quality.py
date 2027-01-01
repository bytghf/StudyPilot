"""校正冲突、锁、版本隔离和非破坏性本地检索。"""
import json
from pathlib import Path
import tempfile
import unittest

import pymupdf

from deeptutor.knowledge.indexing_run import IndexingBusyError, acquire_index_lease
from deeptutor.services.rag.pdf_quality import (
    PdfConflict, correct_page, inspect_pdf, read_page, search_pdf,
)
from deeptutor.services.rag.source_pages import source_digest


class LocalPages(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.key = "reader.pdf"
        self.source = self.root / "raw" / self.key
        self.source.parent.mkdir()
        with pymupdf.open() as doc:
            doc.new_page().insert_text((50, 50), "base line")
            doc.new_page()
            doc.save(self.source)
        self.scope = (self.root, self.key, source_digest(self.source))

    def test_revision_including_undo(self):
        saved = correct_page(*self.scope, 2, "0", "已校对")
        with self.assertRaises(PdfConflict):
            correct_page(*self.scope, 2, "0", "旧编辑框")
        undo = correct_page(*self.scope, 2, saved["revision"], None)
        self.assertFalse(undo["corrected"])
        self.assertNotEqual(undo["revision"], "0")
        self.assertEqual(source_digest(self.source), self.scope[2])

    def test_search_and_changed_version(self):
        correct_page(*self.scope, 2, "0", "㎡" * 100 + "Target")
        hits = search_pdf(*self.scope, "TARGET")["matches"]
        self.assertIn("target", hits[0]["snippet"].lower())
        self.assertEqual(search_pdf(*self.scope, "baseline")["matches"][0]["page"], 1)
        self.source.write_bytes(self.source.read_bytes() + b"\n")
        with self.assertRaises(PdfConflict):
            read_page(*self.scope, 2)
        self.assertEqual(inspect_pdf(self.root, self.key, None)["pages"][1]["status"], "no_text")

    def test_page_filter_before_limit_and_corrected_page(self):
        with pymupdf.open() as pdf:
            for _ in range(53):
                pdf.new_page().insert_text((54, 65), "indexed")
            pdf.new_page()
            self.source.write_bytes(pdf.tobytes(no_new_id=True))
        scope = (self.root, self.key, source_digest(self.source))
        previous = search_pdf(*scope, "indexed")
        self.assertEqual(previous["total"], 53)
        self.assertEqual(len(previous["matches"]), 50)
        self.assertNotIn("applied_pages", previous)
        edit = correct_page(*scope, 54, "0", "indexed correction")
        requested = [54, 53, 54]
        result = search_pdf(*scope, "indexed", requested)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["applied_pages"], requested)
        self.assertEqual([(hit["page"], hit["corrected"]) for hit in result["matches"]],
                         [(53, False), (54, True)])
        self.assertEqual(search_pdf(*scope, "correction", [53])["total"], 0)
        correct_page(*scope, 54, edit["revision"], None)
        self.assertEqual(search_pdf(*scope, "correction", [54])["total"], 0)

    def test_empty_page_filter_and_invalid_ranges(self):
        self.assertEqual(search_pdf(*self.scope, "base", []),
                         {"applied_pages": [], "matches": [], "total": 0})
        for bad in ([True], [0], [-1], [1.0], ["1"], [1, 3], [1] * 10_001):
            with self.subTest(first=bad[0], length=len(bad)), self.assertRaises(ValueError):
                search_pdf(*self.scope, "base", bad)
        self.source.write_bytes(self.source.read_bytes() + b"\n")
        with self.assertRaises(PdfConflict):
            search_pdf(*self.scope, "base", [])

    def test_write_during_upload(self):
        with acquire_index_lease(self.root), self.assertRaises(IndexingBusyError):
            correct_page(*self.scope, 2, "0", "上传中")
        self.assertFalse(read_page(*self.scope, 2)["corrected"])

    def test_incomplete_index_and_untrusted_paths(self):
        bad = self.root / "catalog.json"
        bad.write_text(json.dumps({"schema_version": 1, "pages": []}))
        self.assertEqual(inspect_pdf(self.root, self.key, bad)["index_status"], "mismatch")
        for key in ("../reader.pdf", "/reader.pdf", "d:reader.pdf", "reader.txt"):
            with self.assertRaises(ValueError):
                inspect_pdf(self.root, key, None)
        for page, text in ((3, "a"), (0, "b"), (1, " "), (2, "x"*20001)):
            with self.assertRaises(ValueError):
                correct_page(*self.scope, page, "0", text)
