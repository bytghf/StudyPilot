"""检验范围预筛不会越界、误纳旧版本，且只为选中文档解码。"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from llama_index.core import VectorStoreIndex
from llama_index.core.embeddings import MockEmbedding
from llama_index.core.schema import TextNode

from deeptutor.services.rag.pipelines.llamaindex import current_evidence, retrievers, vector_store


class ScopeScaleTests(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.raw = Path(home.name) / "raw"
        self.raw.mkdir()
        self.file = self.raw / "target.txt"
        self.file.write_bytes(b"old")
        self.digest = current_evidence.source_digest(self.file)

    def index(self, faiss):
        nodes = []
        for i in range(320):
            # 末尾有 2 条路径相同但身份冲突的记录。它们不能进入候选集。
            key = "target.txt" if i in (30, 280) else "other.txt"
            path = self.file if i in (30, 280, 310, 311) else self.raw / key
            metadata = dict(document_key=key, file_path=str(path), page_index=i,
                            source_digest=self.digest, page_status="searchable")
            if i == 280:
                del metadata["document_key"]  # 旧版只保存绝对路径
            nodes.append(TextNode(text=f"本页示例标记 {i}", id_=f"id{i}", metadata=metadata,
                                  excluded_embed_metadata_keys=list(metadata)))
        return VectorStoreIndex(
            nodes, embed_model=MockEmbedding(embed_dim=8),
            storage_context=vector_store.new_faiss_storage_context(8) if faiss else None,
        )

    def test_only_selected_nodes_decoded_and_order_preserved(self):
        index = self.index(False)
        store = index.docstore
        original = store.get_nodes
        with patch.object(store, "get_nodes", wraps=original) as decode:
            selected = retrievers._scope_documents(
                index, retrievers._scope_matcher(("target.txt",), self.raw)
            )
        decode.assert_called_once_with(["id30", "id280"])
        self.assertEqual(list(selected), ["id30", "id280"])

    def test_raw_versions_are_checked_on_every_request_including_cache_hit(self):
        index = self.index(False)
        hits = retrievers.retrieve_scoped_nodes(index, "示例", ["target.txt"], raw_root=self.raw)
        self.assertEqual({h.node.node_id for h in hits}, {"id30", "id280"})
        with patch.object(current_evidence, "source_digest",
                          wraps=current_evidence.source_digest) as digest:
            def retrieve():
                return current_evidence.current_hits(
                    hits, self.raw, self.raw.parent, "示例", 5, ["target.txt"]
                )

            snapshots = [h.model_dump() for h in hits]
            rows, stale = retrieve()
            self.assertFalse(stale)
            self.assertEqual([h.node.node_id for h in rows], [h.node.node_id for h in hits])
            for before, after in zip(hits, rows, strict=True):
                self.assertEqual(after.node.metadata["document_key"], "target.txt")
                self.assertEqual(after.node.metadata["source_digest"], self.digest)
                if before.node.node_id == "id280":
                    self.assertNotIn("document_key", before.node.metadata)
                    self.assertIsNot(after.node, before.node)
            self.assertEqual([h.model_dump() for h in hits], snapshots)
            stat = self.file.stat()
            self.file.write_bytes(b"new")
            os.utime(self.file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            self.assertEqual(retrieve(), ([], True))
            self.assertEqual(digest.call_count, 2)

    @unittest.skipUnless(vector_store.faiss_available(), "未安装可选 FAISS")
    def test_faiss_never_reconstructs_an_out_of_scope_vector(self):
        index = self.index(True)
        store = index.vector_store._faiss_index
        with patch.object(store, "reconstruct", wraps=store.reconstruct) as rebuild:
            rows = retrievers.retrieve_scoped_nodes(
                index, "示例", ["target.txt"], raw_root=self.raw
            )
        self.assertEqual([c.args[0] for c in rebuild.call_args_list], [30, 280])
        self.assertEqual({h.node.node_id for h in rows}, {"id30", "id280"})
        self.assertEqual(retrievers.retrieve_scoped_nodes(
            index, "示例", ["不存在.txt"], raw_root=self.raw
        ), [])
