"""仅在临时目录中实测本地删除，原件、页目录、向量顺序和历史快照分开断言。"""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from llama_index.core import VectorStoreIndex
from llama_index.core.embeddings import MockEmbedding
from llama_index.core.schema import TextNode

from deeptutor.services.rag.index_versioning import (
    EmbeddingSignature,
    resolve_storage_dir_for_read,
    resolve_storage_dir_for_rebuild,
    write_version_meta,
)
from deeptutor.services.rag.pipelines.llamaindex import (
    embedding_adapter,
    index_cleanup,
    retrievers,
    storage,
    vector_store,
)
from deeptutor.services.rag.pipelines.llamaindex.config import VectorIndexConfig


def _hash_tree(path):
    return {
        p.relative_to(path): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in path.rglob("*") if p.is_file()
    }


class IndexCleanupTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="sp02-cleanup-")
        self.addCleanup(temp.cleanup)
        self.addCleanup(storage.clear_index_cache)
        self.kb = Path(temp.name).resolve()
        self.raw = self.kb / "raw"
        self.sig = EmbeddingSignature("offline", "original", 4, "", "")
        self.model = MockEmbedding(embed_dim=4)
        self.old = resolve_storage_dir_for_rebuild(self.kb, self.sig, publication_guard=True)

    def _fixture(self, backend="simple"):
        keys = ["甲/资料.pdf", "乙/资料.pdf", "甲/资料.pdf", "临时离线.pdf"]
        nodes = []
        pages = []
        for i, key in enumerate(keys):
            path = self.raw / key
            path.parent.mkdir(parents=True, exist_ok=True)
            if key != "临时离线.pdf":
                path.write_text(key, encoding="utf8")
            pages.append(dict(document_key=key, page_index=i))
            nodes.append(TextNode(
                id_=str(i), text="删前标记" if key.startswith("甲") else "其余证据",
                metadata={"file_path": str(path), **pages[-1]},
                embedding=[float(j == i) for j in range(4)],
            ))
        ctx = None
        if backend != "simple":
            ctx = vector_store.new_faiss_storage_context(4, VectorIndexConfig(type=backend))
            if ctx is None:
                self.skipTest("FAISS unavailable")
        index = VectorStoreIndex(nodes, storage_context=ctx, embed_model=self.model)
        # 故意反转映射的插入顺序，保留每个向量和节点的真实对应关系。
        index.index_struct.nodes_dict = dict(reversed(index.index_struct.nodes_dict.items()))
        index.storage_context.index_store.add_index_struct(index.index_struct)
        index.storage_context.persist(persist_dir=str(self.old))
        (self.old / "source_pages.json").write_text(json.dumps({"pages": pages}), encoding="utf8")
        (self.old / ".embedding-checkpoint.json").write_text(json.dumps({
            "schema": 1, "action": "rebuild", "provider": "llamaindex",
            "sources": {key: {"completed": True} for key in keys},
        }), encoding="utf8")
        write_version_meta(
            self.kb, self.sig, self.old, inferred_dimension=True,
            inferred_from_version="version-0", inference_token="kept",
        )
        (self.raw / keys[0]).unlink()

    def _active(self):
        return resolve_storage_dir_for_read(self.kb, self.sig)

    def _remove(self, key="甲/资料.pdf"):
        with patch.object(embedding_adapter, "current_embedding", side_effect=AssertionError):
            return index_cleanup.compact_deleted_document(self.kb, key, self.sig.hash())

    def _exercise(self, backend):
        self._fixture(backend)
        baseline = _hash_tree(self.old)
        outcome = self._remove()
        self.assertEqual(outcome["status"], "compacted")
        self.assertEqual((outcome["removed_nodes"], outcome["remaining_nodes"]), (2, 2))
        self.assertEqual(baseline, _hash_tree(self.old))
        current = self._active()
        self.assertNotEqual(current, self.old)
        meta = json.loads((current / "meta.json").read_bytes())
        self.assertEqual(meta["inference_token"], "kept")
        self.assertEqual(meta["inferred_from_version"], "version-0")
        with patch.object(embedding_adapter, "current_embedding", return_value=self.model):
            self.assertEqual(storage.verify_persisted_index(current), 4)
            index = vector_store.load_index(current)
        self.assertEqual(set(index.docstore.docs), {"1", "3"})
        for row, node_id in index.index_struct.nodes_dict.items():
            vec = (index.vector_store.get(row) if backend == "simple"
                   else index.vector_store.client.reconstruct(int(row)).tolist())
            self.assertEqual(vec, [float(j == int(node_id)) for j in range(4)])
        pages = json.loads((current / "source_pages.json").read_bytes())["pages"]
        remaining = {"乙/资料.pdf", "临时离线.pdf"}
        self.assertEqual({p["document_key"] for p in pages}, remaining)
        self.assertEqual(set(storage._read_embedding_checkpoint(current)["sources"]), remaining)
        if retrievers.bm25_available():
            self.assertTrue(retrievers.has_complete_bm25_sidecar(index, current))
            lexical = retrievers.build_bm25_retriever(index, current, top_k=2)
            self.assertEqual({r["node_id"] for r in lexical.corpus}, {"1", "3"})
        self.assertEqual(self._remove()["status"], "noop")
        self.assertEqual(current, self._active())

    def test_simple(self):
        self._exercise("simple")

    def test_flat(self):
        self._exercise("flat")

    def test_hnsw(self):
        self._exercise("hnsw")

    def test_unsupported_secondary_store_is_preserved(self):
        self._fixture("flat")
        (self.old / "other__vector_store.json").write_bytes(b"{}")
        baseline = _hash_tree(self.old)
        self.assertEqual(self._remove()["status"], "deferred")
        self.assertEqual(self._active(), self.old)
        self.assertEqual(baseline, _hash_tree(self.old))

    def test_last_source_then_incremental_add(self):
        self._fixture("flat")
        self.assertEqual(self._remove()["remaining_nodes"], 2)
        (self.raw / "乙/资料.pdf").unlink()
        self.assertEqual(self._remove("乙/资料.pdf")["remaining_nodes"], 1)
        self.assertEqual(self._remove("临时离线.pdf")["remaining_nodes"], 0)
        empty = self._active()
        self.assertFalse((empty / retrievers.BM25_PERSIST_DIRNAME).exists())
        with patch.object(embedding_adapter, "current_embedding", return_value=self.model):
            with patch.object(retrievers, "retrieve_nodes", side_effect=AssertionError):
                self.assertEqual(storage.retrieve_nodes(empty, "不存在的问题"), [])
            self.assertEqual(vector_store.load_index(empty).vector_store.client.ntotal, 0)
            new = resolve_storage_dir_for_rebuild(self.kb, self.sig, publication_guard=True)
            node = TextNode(id_="new", text="新资料", embedding=[0.0, 0.0, 0.0, 1.0],
                            metadata={"document_key": "甲/资料.pdf"})
            (self.raw / "甲/资料.pdf").write_text("新资料", encoding="utf8")
            self.assertEqual(storage.insert_documents(empty, new, [node]), 1)
            self.assertEqual(storage.verify_persisted_index(new), 4)
            self.assertEqual(set(vector_store.load_index(new).docstore.docs), {"new"})

    def test_preserves_baseline_on_failure_and_retry(self):
        self._fixture()
        baseline = _hash_tree(self.old)
        with patch.object(index_cleanup, "write_version_meta", side_effect=OSError("offline")):
            self.assertEqual(self._remove()["status"], "deferred")
        self.assertEqual(self.old, self._active())
        self.assertEqual(baseline, _hash_tree(self.old))
        self.assertEqual(list(self.kb.glob("version-*")), [self.old])
        self.assertEqual(self._remove()["status"], "compacted")

    def test_recreated_before_publication_is_not_removed(self):
        self._fixture()
        def recreate(*args, **kwargs):
            (self.raw / "甲/资料.pdf").write_text("已重传", encoding="utf8")
        with patch.object(storage, "_persist_bm25_sidecar", side_effect=recreate):
            self.assertEqual(self._remove()["status"], "deferred")
        self.assertEqual(self._active(), self.old)
        self.assertEqual((self.raw / "甲/资料.pdf").read_text(encoding="utf8"), "已重传")

    def test_invalid_key_ambiguous_binding_and_live_raw_preserved(self):
        self._fixture()
        for key in ["乙/资料.pdf", "../资料.pdf", "甲/../甲/资料.pdf"]:
            self.assertEqual(self._remove(key)["status"], "deferred")
        self.assertEqual(index_cleanup.compact_deleted_document(
            self.kb, "甲/资料.pdf", None
        )["status"], "deferred")
        self.assertEqual(self.old, self._active())
