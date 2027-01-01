"""仅用本地原创单页 PDF，区分换版被拒、首次拒绝、存储故障和已有版本失效。"""
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

import pymupdf

from deeptutor.knowledge.add_documents import DocumentAdder
from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.services.material_access import MaterialDenied
from deeptutor.services.rag.index_versioning import META_FILENAME
from deeptutor.services.rag.source_pages import CATALOG_FILENAME, SOURCE_SCHEMA_VERSION, source_digest
from deeptutor.services.rag.upload_snapshot import UploadSnapshot, process_staged_upload
from deeptutor.services.setup.data_volume import DataVolumePermissionError


class RejectedReplacementTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.kb = self.base / "demo"
        raw = self.kb / "raw"
        raw.mkdir(parents=True)
        self.old = raw / "unit.pdf"
        with pymupdf.open() as doc:
            doc.new_page().insert_text((55, 55), "Old test paper 7")
            doc.save(self.old)
        self.version = self.kb / "version-1"
        self.version.mkdir()
        (self.version / META_FILENAME).write_text(json.dumps({
            "signature": "fixture1", "provider": "llamaindex", "state": "published"
        }), encoding="utf8")
        self.catalog = self.version / CATALOG_FILENAME
        self.catalog.write_text(json.dumps({
            "schema_version": SOURCE_SCHEMA_VERSION,
            "pages": [{"document_key": self.old.name, "page_index": 0, "parser_signature": "p",
                       "source_schema_version": SOURCE_SCHEMA_VERSION,
                       "source_digest": source_digest(self.old), "page_status": "searchable"}]
        }), encoding="utf8")
        self.batch = UploadSnapshot(raw)
        self.addCleanup(self.batch.close)
        src = self.batch.incoming / self.old.name
        with pymupdf.open() as doc:
            doc.new_page().insert_text((55, 55), "New test paper 8")
            doc.save(src)
        self.batch.prepare([str(src)])
        self.batch.previous_signature = "fixture1"

    def test_denial_and_disk_error_stay_distinct(self):
        adder = DocumentAdder.__new__(DocumentAdder)
        adder.progress_tracker = None
        adder.kb_name, adder.kb_dir = "demo", self.kb
        adder.base_dir, adder.rag_provider = self.base, "llamaindex"
        for files in ([self.old], [self.old, self.old.with_name("extra.pdf")]):
            for cause, expected in ((MaterialDenied(), MaterialDenied),
                                    (PermissionError("disk"), DataVolumePermissionError)):
                with self.subTest(files=len(files), expected=expected.__name__), patch(
                    "deeptutor.knowledge.add_documents.RAGService"
                ) as service:
                    mocked = AsyncMock(side_effect=cause)
                    service.return_value.add_documents = mocked
                    with self.assertRaises(expected):
                        asyncio.run(adder.process_new_documents(files))
                    mocked.assert_awaited_once()

    def test_requires_prior_published_signature(self):
        for signature in (None, "", "another"):
            self.batch.previous_signature = signature
            self.assertFalse(self.batch.verify_rejected_replacement())
            self.assertIsNone(self.batch.retained_signature)

    def test_unchanged_catalog_and_original_required(self):
        self.assertTrue(self.batch.verify_rejected_replacement())
        backup = self.catalog.read_bytes()
        self.catalog.write_text("{}", encoding="utf8")
        self.assertFalse(self.batch.verify_rejected_replacement())
        self.assertIsNone(self.batch.retained_signature)
        self.catalog.write_bytes(backup)
        self.old.write_bytes((self.batch.incoming / self.old.name).read_bytes())
        self.assertFalse(self.batch.verify_rejected_replacement())

    def test_no_retention_after_commit_started(self):
        (self.batch.temp / ".recovery.json").write_text("{}", encoding="utf8")
        self.assertFalse(self.batch.verify_rejected_replacement())

    def test_update_fails_but_old_version_remains_ready_after_reload(self):
        async def finish():
            self.assertTrue(self.batch.verify_rejected_replacement())
            for prior_task, error, expected in (
                ("job", MaterialDenied.error_code, "ready"),
                ("job", "disk_write_error", "error"),
                ("other", MaterialDenied.error_code, "error"),
            ):
                entry = dict(status="processing", embedding_signature="fixture1",
                             rag_provider="llamaindex", progress={"task_id": prior_task},
                             last_completed_at="unchanged")
                (self.base / "kb_config.json").write_text(json.dumps(
                    {"knowledge_bases": {"demo": entry}}), encoding="utf8")
                manager = KnowledgeBaseManager(self.base)
                manager.update_kb_status("demo", "error", {
                    "stage": "error", "task_id": "job", "error_code": error, "error": "blocked"
                })
                saved = KnowledgeBaseManager(self.base).get_kb_entry("demo")
                self.assertEqual(saved["status"], expected)
                self.assertEqual(saved["progress"]["stage"], "error")
                self.assertEqual(saved["last_error"], "blocked")
                self.assertEqual(saved["last_completed_at"], "unchanged")
                self.assertEqual(saved["embedding_signature"], "fixture1")
        with patch("deeptutor.services.pocketbase_client.is_pocketbase_enabled", return_value=False):
            asyncio.run(process_staged_upload(finish, self.batch))
