"""离线核对 PDF 页目录的去重、冲突拦截与更新。"""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import pymupdf

from deeptutor.services.rag.pipelines.llamaindex.exercise_lookup import _scoped_pages
from deeptutor.services.rag.source_pages import (
    CATALOG_FILENAME,
    SOURCE_SCHEMA_VERSION,
    SourcePageError,
    persist_page_catalog,
    source_digest,
)


class CatalogConflictTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pdf = self.root / "book.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page()
            pdf.save(self.pdf)
        self.row = dict(
            document_key=self.pdf.name, page_index=0, page=1, page_count=1,
            source_schema_version=SOURCE_SCHEMA_VERSION, source_digest=source_digest(self.pdf),
            parser_signature="fixture", page_status="searchable",
        )
        self.other = dict(self.row, document_key="other.pdf")
        self.scan = dict(self.row, page_status="needs_ocr")
        self.catalog = self.root / CATALOG_FILENAME

    def write(self, *rows):
        persist_page_catalog([SimpleNamespace(metadata=row) for row in rows], self.root)

    def read(self, *rows):
        return _scoped_pages(
            self.pdf, self.pdf.name, {"schema_version": SOURCE_SCHEMA_VERSION, "pages": rows}
        )

    def test_identical_repeats_collapse_and_other_keys_stay(self):
        self.write(self.row, self.other, dict(self.row, file_path="private"))
        self.assertEqual(json.loads(self.catalog.read_bytes())["pages"], [self.row, self.other])
        self.assertEqual(self.read(self.row, self.other, self.row), {1: self.row})

    def test_conflict_aborts_before_replacing_previous_catalog(self):
        self.write(self.row, self.other)
        before = self.catalog.read_bytes()
        for pair in ((self.row, self.scan), (self.scan, self.row)):
            with self.assertRaises(SourcePageError):
                self.write(*pair)
            self.assertEqual(self.catalog.read_bytes(), before)
            self.assertEqual(self.read(*pair), {})

    def test_update_replaces_one_file_without_touching_other(self):
        self.write(self.row, self.other)
        self.write(self.scan)
        rows = json.loads(self.catalog.read_bytes())["pages"]
        self.assertEqual(rows, [self.other, self.scan])
        self.assertEqual(self.read(*rows), {1: self.scan})

    def test_wrong_page_or_total_rejected_but_optional_for_old_catalogs(self):
        for changes in ({"page": 2}, {"page_count": 2}, {"page": True}, {"page_count": True}):
            self.assertEqual(self.read(dict(self.row, **changes)), {})
        old = {k: v for k, v in self.row.items() if k not in {"page", "page_count"}}
        self.assertEqual(self.read(old), {1: old})
