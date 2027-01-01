"""不联网核对版本过滤、题干配对和 BM25 中文切分。"""

import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from llama_index.core.schema import NodeWithScore, TextNode

from deeptutor.services.rag.pipelines.llamaindex.current_evidence import (
    bind_source_versions,
    current_hits,
)
from deeptutor.services.rag.pipelines.llamaindex.exercise_lookup import _source_hash
from deeptutor.services.rag.pipelines.llamaindex.retrievers import BM25_TOKEN_PATTERN
from deeptutor.services.rag.source_pages import source_digest


class CurrentEvidenceTests(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.raw = Path(home.name) / "raw"
        self.raw.mkdir()
        self.file = self.raw / "notes.txt"
        self.file.write_bytes(b"version A")

    def hit(self, text, page=0, path=None, **meta):
        node = TextNode(
            text=text, metadata={"file_path": str(path or self.file), "page_index": page, **meta}
        )
        bind_source_versions([node], self.raw)
        return NodeWithScore(node=node, score=1.0)

    def select(self, hits, query="例题 2.1", keys=None):
        return current_hits(hits, self.raw, self.raw.parent, query, 5, keys)

    def test_same_name_same_size_same_timestamp_replacement_and_delete(self):
        old = self.hit("例题 2.1 上限为 2")
        stat = self.file.stat()
        key = (str(self.file), stat.st_mtime_ns, stat.st_size)
        old_id = _source_hash(*key)
        self.file.write_bytes(b"version B")
        os.utime(self.file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        new = self.hit("例题 2.1 上限为 3")
        self.assertNotEqual(old_id, _source_hash(*key))
        for keys in (None, ["notes.txt"]):
            self.assertEqual(self.select([old, new], keys=keys), ([new], True))
        self.file.unlink()
        self.assertEqual(self.select([old, new]), ([], True))

    def test_selection_rechecked_and_no_escape(self):
        hit = self.hit("local")
        self.assertEqual(self.select([hit], keys=[]), ([], True))
        self.assertEqual(self.select([hit], keys=["other.txt"]), ([], True))
        outside = self.raw.parent / "outside.txt"
        outside.write_bytes(self.file.read_bytes())
        hit.node.metadata["document_key"] = "../outside.txt"
        self.assertEqual(self.select([hit]), ([], True))

    def test_unverified_legacy_node_requires_rebuild(self):
        node = self.hit("legacy")
        self.assertEqual(node.node.metadata.pop("source_digest"), source_digest(self.file))
        self.assertEqual(self.select([node]), ([], True))

    def test_legacy_text_returns_verified_identity_without_changing_shared_node(self):
        self.write_checkpoint()
        for missing in (("document_key",), ("source_digest",), ("document_key", "source_digest")):
            hit = self.hit("旧版说明")
            for key in missing:
                hit.node.metadata.pop(key)
            original = hit.model_dump()
            rows, stale = self.select([hit], "说明", ["notes.txt"])
            self.assertFalse(stale)
            self.assertEqual(len(rows), 1)
            self.assertIsNot(rows[0].node, hit.node)
            self.assertEqual(rows[0].node.metadata["document_key"], "notes.txt")
            self.assertEqual(rows[0].node.metadata["source_digest"], source_digest(self.file))
            self.assertEqual(rows[0].node.node_id, hit.node.node_id)
            self.assertEqual(hit.model_dump(), original)
            self.assertEqual(self.select([hit], "说明", ["other.txt"]), ([], True))

    def write_checkpoint(self, **override):
        source = dict(path=str(self.file), source_hash=source_digest(self.file), completed=True)
        source.update(override)
        checkpoint = dict(schema=1, provider="llamaindex", action="rebuild",
                          signature="demo", sources={"notes.txt": source})
        (self.raw.parent / ".embedding-checkpoint.json").write_text(
            json.dumps(checkpoint), encoding="utf8"
        )
        (self.raw.parent / "meta.json").write_text('{"signature":"demo"}', encoding="utf8")

    def test_legacy_text_rejects_partial_foreign_or_stale_receipts(self):
        hit = self.hit("旧版说明")
        hit.node.metadata.pop("document_key")
        hit.node.metadata.pop("source_digest")
        for kwargs in (dict(completed=False), dict(source_hash="0" * 64),
                       dict(path=str(self.raw / "other.txt"))):
            self.write_checkpoint(**kwargs)
            self.assertEqual(self.select([hit], "说明"), ([], True))
        self.write_checkpoint()
        (self.raw.parent / "meta.json").write_text('{"signature":"other"}', encoding="utf8")
        self.assertEqual(self.select([hit], "说明"), ([], True))
        self.write_checkpoint()
        self.file.write_bytes(b"version B")
        self.assertEqual(self.select([hit], "说明"), ([], True))

    def test_only_same_source_joins_stem_and_solution(self):
        other = self.raw / "other.txt"
        other.write_bytes(b"another book")
        stem = self.hit("例题 2.1 跨页", 1)
        continuation = self.hit("例题 2.1 续，解析 2.1", 2)
        hits = [
            self.hit("解析 2.1 其他资料", 1, other),
            self.hit("例题 2.10 另一题"),
            continuation,
            stem,
            self.hit(stem.node.text, 1),
        ]
        self.assertEqual(self.select(hits), ([stem, continuation], False))

    def test_numbered_exam(self):
        q = self.hit("题号 7：页大小", 0)
        a = self.hit("解析 7：页号", 1)
        hits = [self.hit("第7章 习题"), a, q]
        self.assertEqual(self.select(hits, "第7题")[0], [q, a])
        self.assertEqual(self.select(hits, "解析 7")[0], [a, q])

    def test_body_precedes_cover_and_scan(self):
        cover = self.hit("封面：积分与矩阵")
        body = self.hit("例题 2.2 矩阵乘法", 2)
        scan = self.hit("占位", 3, page_status="needs_ocr")
        self.assertEqual(self.select([cover, scan, body], "矩阵"), ([body, cover], False))

    def test_bigrams_and_dotted_ids(self):
        split = re.compile(BM25_TOKEN_PATTERN).findall
        self.assertEqual(split("页内偏移"), ["页内", "内偏", "偏移"])
        self.assertEqual(split("习题2.6.8 §3.4 ARP"), ["习题", "2.6.8", "3.4", "ARP"])
        self.assertEqual(split("第7题"), ["第", "7", "题"])
