"""隔离 PDF 上传、重复识别、同名替换和本地模拟向量索引。"""

import asyncio
from contextlib import nullcontext
from io import BytesIO
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from llama_index.core.embeddings import MockEmbedding
from llama_index.core.schema import TextNode
import pymupdf

from deeptutor.api.routers.knowledge import _save_uploaded_files, _validate_upload_batch
from deeptutor.knowledge.add_documents import DocumentAdder
from deeptutor.services.rag.index_versioning import META_FILENAME
from deeptutor.services.rag.pipelines.llamaindex import embedding_adapter, ingestion, storage
from deeptutor.services.rag.source_pages import CATALOG_FILENAME, build_pdf_documents
from deeptutor.services.rag.upload_snapshot import (
    UploadPathConflict,
    UploadSnapshot,
    process_staged_upload,
)


def pdf(label):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), label)
        return doc.tobytes()


class UploadDeduplication(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "sample"
        self.raw = self.root / "raw"
        self.raw.mkdir(parents=True)
        self.adder = DocumentAdder("sample", str(self.base), rag_provider="llamaindex")
        self.version = None
        self.first, self.other, self.updated = map(pdf, ["original", "untouched", "new version"])
        embed = MockEmbedding(embed_dim=4)
        for obj, name, value in [
            (ingestion, "current_embedding", embed),
            (embedding_adapter, "current_embedding", embed),
            (storage.vector_store, "storage_context_for_nodes", None),
            (storage, "_persist_bm25_sidecar", None),
        ]:
            self.enterContext(patch.object(obj, name, return_value=value))
        self.enterContext(patch("deeptutor.services.pocketbase_client.is_pocketbase_enabled",
                                return_value=False))

    def send(self, incoming, trust=True, fail=False):
        batch = UploadSnapshot(self.raw)
        self.addCleanup(batch.close)
        files = [UploadFile(BytesIO(data), filename=Path(key).name) for key, data in incoming.items()]
        _, paths = _save_uploaded_files(files, batch.incoming, {".pdf"}, rel_paths=list(incoming))
        if self.version and trust:
            batch.previous_signature = self.version.name
        paths = batch.prepare(paths, trust_index=trust)
        if not paths:
            return [], batch.duplicates

        async def index():
            files = await asyncio.to_thread(self.adder.add_documents, paths)
            self.assertEqual(files, list(map(Path, paths)))
            docs = []
            for dest in files:
                source = batch.staged(dest) if batch.expected else dest
                parsed = SimpleNamespace(blocks=[], parser_signature="p", engine="native_pdf")
                for doc in build_pdf_documents(source, parsed, batch.temp if batch.expected else self.root):
                    docs.append(TextNode(text=doc.text, metadata=doc.metadata, embedding=[1.0] * 4))
            if batch.expected:
                batch.remap(docs)
            new = self.root / ("version-2" if self.version else "version-1")
            new.mkdir()
            if self.version:
                storage.insert_documents(self.version, new, docs)
            else:
                storage.create_index(docs, new)
            manager = batch.commit(batch.prepare_commit(docs)) if batch.expected else nullcontext()
            with manager:
                if fail:
                    raise ValueError("模拟发布失败")
                (new / META_FILENAME).write_text(json.dumps({
                    "signature": new.name, "provider": "llamaindex", "state": "published"
                }), encoding="utf8")
                self.version = new
            for dest in files:
                self.adder._record_successful_hash(dest)
            return [dest.relative_to(self.raw).as_posix() for dest in files]

        return asyncio.run(process_staged_upload(index, batch)), batch.duplicates

    def test_same_batch_then_repeat_by_name_and_content(self):
        received, skipped = self.send({"a.pdf": self.first, "nested/b.pdf": self.first})
        self.assertEqual(received, ["a.pdf"])
        self.assertEqual(skipped, [{"path": "nested/b.pdf", "duplicate_of": "a.pdf"}])
        received, skipped = self.send({"a.pdf": self.first, "copy.pdf": self.first})
        self.assertEqual(received, [])
        self.assertEqual([d["duplicate_of"] for d in skipped], ["a.pdf", "a.pdf"])
        self.assertEqual(list(self.raw.rglob("*.pdf")), [self.raw / "a.pdf"])

    def test_initial_catalog_without_incremental_hashes(self):
        self.send({"docs/a.pdf": self.first})
        (self.root / "metadata.json").write_text("{}", encoding="utf8")
        self.assertEqual(self.send({"copy.pdf": self.first}),
                         ([], [{"path": "copy.pdf", "duplicate_of": "docs/a.pdf"}]))

    def test_mixed_replacement_keeps_unrelated_and_replaces_old_vectors(self):
        self.send({"a.pdf": self.first, "b.pdf": self.other})
        added, skipped = self.send({"alias.pdf": self.updated, "a.pdf": self.updated,
                                    "b.pdf": self.other, "c.pdf": pdf("added")})
        self.assertEqual(added, ["a.pdf", "c.pdf"])
        self.assertEqual({d["path"] for d in skipped}, {"alias.pdf", "b.pdf"})
        self.assertEqual((self.raw / "a.pdf").read_bytes(), self.updated)
        self.assertEqual((self.raw / "b.pdf").read_bytes(), self.other)
        self.assertFalse((self.raw / "alias.pdf").exists())
        index = storage.vector_store.load_index(self.version)
        self.assertCountEqual([node.text for node in index.docstore.docs.values()],
                              ["new version", "untouched", "added"])

    def test_failed_replacement_keeps_previous_file(self):
        self.send({"a.pdf": self.first})
        with self.assertRaisesRegex(ValueError, "模拟发布失败"):
            self.send({"a.pdf": self.updated}, fail=True)
        self.assertEqual((self.raw / "a.pdf").read_bytes(), self.first)

    def test_unindexed_raw_is_retryable(self):
        (self.raw / "a.pdf").write_bytes(self.first)
        self.assertEqual(self.send({"a.pdf": self.first}), (["a.pdf"], []))

    def test_missing_page_records_and_stale_hash_do_not_skip_retry(self):
        self.send({"a.pdf": self.first})
        catalog = self.version / CATALOG_FILENAME
        rows = json.loads(catalog.read_bytes())
        rows["pages"] = []
        catalog.write_text(json.dumps(rows), encoding="utf8")
        self.assertEqual(self.send({"a.pdf": self.first}), (["a.pdf"], []))

    def test_old_content_in_same_batch_is_not_lost_when_its_source_changes(self):
        self.send({"a.pdf": self.first})
        self.assertEqual(self.send({"a.pdf": self.updated, "b.pdf": self.first}),
                         (["a.pdf", "b.pdf"], []))
        index = storage.vector_store.load_index(self.version)
        self.assertCountEqual([node.text for node in index.docstore.docs.values()],
                              ["new version", "original"])

    def test_duplicate_replacement_does_not_overwrite_existing_file(self):
        self.send({"a.pdf": self.first, "b.pdf": self.other})
        self.assertEqual(self.send({"a.pdf": self.other}),
                         ([], [{"path": "a.pdf", "duplicate_of": "b.pdf"}]))
        self.assertEqual((self.raw / "a.pdf").read_bytes(), self.first)

    def test_nonready_library_keeps_retryable_files(self):
        self.send({"a.pdf": self.first})
        self.assertEqual(self.send({"a.pdf": self.first}, trust=False), (["a.pdf"], []))

    def test_case_conflict_checked_before_registering_library(self):
        for keys in (["A.pdf", "a.pdf"], ["A/Unit/1.pdf", "A/unit/2.pdf"]):
            files = [UploadFile(BytesIO(self.first), filename=Path(key).name) for key in keys]
            with self.subTest(keys=keys), patch("deeptutor.api.routers.knowledge.Path", PureWindowsPath):
                with self.assertRaises(HTTPException) as error:
                    _validate_upload_batch(files, {".pdf"}, keys)
                self.assertEqual(error.exception.status_code, 400)
                self.assertIn("大小写冲突", error.exception.detail)
            with patch("deeptutor.api.routers.knowledge.Path", PurePosixPath):
                rows = _validate_upload_batch(files, {".pdf"}, keys)
                self.assertEqual([row["path"] for row in rows], keys)

    def test_alias_update_does_not_overwrite_original_or_partially_append(self):
        original = "Course/Unit/A.pdf"
        self.send({original: self.first})
        for alias in ("Course/Unit/a.pdf", "Course/unit/A.pdf"):
            with self.subTest(alias=alias):
                if (self.raw / alias).exists():
                    with self.assertRaisesRegex(UploadPathConflict, original):
                        self.send({"added.pdf": self.other, alias: self.updated})
                    self.assertFalse((self.raw / "added.pdf").exists())
                    self.assertEqual(self.send({alias: self.first}),
                                     ([], [{"path": alias, "duplicate_of": original}]))
                else:
                    incoming = pdf(alias)
                    self.assertEqual(self.send({alias: incoming}), ([alias], []))
                    self.assertEqual((self.raw / alias).read_bytes(), incoming)
                self.assertEqual((self.raw / original).read_bytes(), self.first)
