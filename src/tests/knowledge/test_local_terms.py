"""在独立进程中复测本机索引。项目 Python 可直接运行此文件。"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class LocalIndexTests(unittest.TestCase):
    def test_local_catalog_lifecycle(self):
        """隔离模块单例、临时目录和网络审计，避免接触运行中的用户库。"""
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--isolated"],
            check=True, cwd=ROOT, timeout=150,
        )


async def exercise(home: Path) -> None:
    import httpx
    import pymupdf
    from fastapi import FastAPI, HTTPException

    from deeptutor.api.routers import knowledge as kb
    from deeptutor.runtime.worker_tasks import extract_document_to_markdown
    from deeptutor.services.config.model_catalog import ModelCatalogService
    from deeptutor.services.embedding.adapters.local_terms import term_vector
    from deeptutor.services.embedding.client import EmbeddingClient, _resolve_adapter_class
    from deeptutor.services.embedding.config import (
        LOCAL_TERMS_SELECTION, embedding_config_scope, get_embedding_config,
    )
    from deeptutor.services.material_access import (
        Material, MaterialDenied, permission_rows, require_access,
    )
    from deeptutor.services.parsing.engines.text_only import engine
    from deeptutor.services.parsing.service import ParseService
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.rag import query_rewrite
    from deeptutor.services.rag.embedding_binding import binding_status
    from deeptutor.services.rag.embedding_signature import signature_from_config
    from deeptutor.services.rag.pipelines.llamaindex import config as retrieval
    from deeptutor.services.rag.reader_selection import build_selection
    from deeptutor.services.rag.service import RAGService

    def pdf(text):
        with pymupdf.open() as doc:
            doc.new_page().insert_text((50, 70), "Cover")
            doc.new_page().insert_text((50, 70), text, fontname="china-s")
            return doc.tobytes(no_new_id=True)

    def extract(task, src, dest, *, kwargs):
        # 网络审计下禁止创建子进程。使用生产解析器的同一个提取函数。
        assert task == "deeptutor.runtime.worker_tasks:extract_document_to_markdown"
        assert all(Path(x).resolve().is_relative_to(home) for x in (src, dest))
        return extract_document_to_markdown(src, dest, **kwargs)

    base = get_path_service().get_knowledge_bases_root()
    assert base.resolve().is_relative_to(home)
    assert get_path_service().get_parse_cache_root().resolve().is_relative_to(home)
    engine.run_in_isolated_process_sync = extract
    local = get_embedding_config(dict(LOCAL_TERMS_SELECTION), catalog={})
    assert local.provider_mode == "local" and not local.api_key and local.dim == 1024
    assert get_embedding_config(LOCAL_TERMS_SELECTION, catalog={}) is not local
    model = json.dumps(LOCAL_TERMS_SELECTION)
    for other in ("graphrag", "lightrag", "pageindex"):
        try:
            kb._resolve_embedding_form(model, other)
        except HTTPException as exc:
            assert exc.status_code == 400
        else:
            raise AssertionError(other)
    assert binding_status({"embedding_selection": LOCAL_TERMS_SELECTION,
                           "embedding_signature": "wrong"}, catalog={})[0] == "changed"
    assert binding_status({"embedding_selection": {"profile_id": "missing", "model_id": "missing"}},
                          catalog={})[0] == "missing"
    c = EmbeddingClient(local)
    assert not c.supports_multimodal_contents()
    q, related, unrelated = await c.embed(["页表", "页表映射", "定积分"])
    assert sum(a*b for a,b in zip(q, related)) > sum(a*b for a,b in zip(q, unrelated))
    assert all(math.isclose(math.hypot(*term_vector(t)), 1.0) for t in ("", "∫", "中文", "IPv6"))
    assert term_vector("ＴＣＰ") == term_vector("tcp")
    with embedding_config_scope(local), patch.object(
        retrieval, "_load_runtime_settings", return_value={"reranker_model": "user/cloud"}
    ):
        assert not retrieval.retrieval_config_from_settings().reranker_model
    print("PASS 配置、词项相似度、独立签名与引擎限制", flush=True)

    app = FastAPI()
    app.include_router(kb.router)
    db = "literal07"
    path, key = "/knowledge-bases", "A.pdf"
    addr = path + "/" + db
    root = base / db
    first, second, other = "页表映射", "地址转换", "定积分"
    assert not permission_rows()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://test", trust_env=False) as api:
        def entry(name=db):
            return kb._load_kb_entry_or_404(kb.get_kb_manager(), name)

        async def upload(name, body, *, creating=None):
            form = {"rel_paths": [name]}
            if creating:
                form.update(name=creating, rag_provider="llamaindex", embedding_model=model)
            response = await api.post(
                path if creating else addr + "/upload", data=form,
                files=[("files", (name, body, "application/pdf"))],
            )
            assert response.status_code == 200, response.text[:300]

        async def current():
            meta = entry()
            assert meta["status"] == "ready", str(meta.get("progress"))[:400]
            assert meta["embedding_signature"] == signature_from_config(local).hash()
            assert meta["embedding_selection"] == LOCAL_TERMS_SELECTION
            assert binding_status(meta, kb_dir=root, catalog={}) == ("ready", local)
            response = await api.get(addr+"/document-scope", params={"source_path": key})
            assert response.status_code == 200, response.text[:240]
            return {"source_path": key, "source_hash": response.json()["source_hash"]}

        async def search(info, text, total):
            r = await api.post(addr+"/pdf-local-search", json={**info, "query": text})
            assert r.status_code == 200 and r.json()["total"] == total
            if total:
                assert r.json()["matches"][0]["page"] == 2

        # 使用全新、没有用户密钥的临时目录。禁止调用任何外部适配器。
        with patch("deeptutor.services.embedding.client._resolve_adapter_class",
                   side_effect=AssertionError("本机模式调用了外部适配器")) as external:
            with patch.object(ParseService, "active_engine", return_value="mineru"):
                await upload(key, pdf(first), creating=db)
                original = await current()
                readiness = await api.get(addr + "/indexing-readiness")
            assert readiness.status_code == 200 and readiness.json()["embedding_model"] == local.model
            assert readiness.json()["parser"] == "text_only" and readiness.json()["ready"]
            quality = await api.get(addr+"/pdf-quality", params={"source_path": key})
            assert quality.status_code == 200 and quality.json()["index_status"] == "ready"
            await search(original, first, 1)
            local_search = addr + "/pdf-local-search"
            request = {**original, "query": first}
            for pages, total in (([], 0), ([1], 0), ([2, 1, 2], 1)):
                r = await api.post(local_search, json={**request, "pages": pages})
                assert r.status_code == 200, r.text[:200]
                assert r.json()["total"] == total and r.json()["applied_pages"] == pages
            for pages in (None, [True], [1.0], ["1"], [0], [2, 3], [1] * 10_001):
                r = await api.post(local_search, json={**request, "pages": pages})
                assert r.status_code == 422, r.text[:200]
            print("PASS 物理页筛选、空列表、越界、类型和长度限制", flush=True)
            page = {**original, "page": 2}
            layer = await api.get(addr+"/source-text", params=page)
            assert layer.status_code == 200 and layer.json()["lines"][0]["text"] == first
            image = await api.get(addr+"/source-page", params=page)
            assert image.status_code == 200 and image.headers["X-Source-Page-Count"] == "2"
            area = dict(page=2, kind="text", start=0, end=2)
            assert build_selection(root, key, original["source_hash"], area) == ("页表", None, None)
            print("PASS 无密钥新建、原页、全文检索和划选", flush=True)

            await upload("B.pdf", pdf(other))
            assert await current() == original
            service = RAGService(kb_base_dir=str(base))
            with patch.object(query_rewrite, "maybe_rewrite", wraps=query_rewrite.maybe_rewrite) as rewrite:
                answer = await service.search(first, db, rewrite=True, document_keys=[key])
                assert rewrite.await_args.kwargs["rewrite"] is False
                assert first in answer["content"] and other not in answer["content"], str(answer)[:400]

            await upload(key, pdf(second))
            new = await current()
            assert new != original
            r = await api.post(local_search, json={**request, "pages": []})
            assert r.status_code == 409, r.text[:200]
            await search(new, second, 1)
            await search(new, first, 0)
            stale = await api.get(addr+"/source-text", params=page)
            assert stale.status_code == 422
            req = await api.post(addr+"/reindex", data={"embedding_model": model})
            assert req.status_code == 200, req.text[:200]
            assert await current() == new
            assert not permission_rows()
            external.assert_not_called()
            print("PASS 追加、限定检索、同名换版、旧选区失效、按库重建", flush=True)

        # 本机允许阅读不代表允许把选项、题干或文档发给远端。
        item = Material.version(key, new["source_hash"], kb=db)
        try:
            require_access("https://outside.invalid", "sample", "chat", materials=[item])
        except MaterialDenied:
            pass
        else:
            raise AssertionError("本机选择意外授予了外发权限")

        original_catalog = ModelCatalogService.load

        def catalog(self):
            assert self.path.resolve().is_relative_to(home)
            data = original_catalog(self)
            data["services"]["embedding"].update(
                active_profile_id="offline", active_model_id="offline16",
                profiles=[dict(id="offline", name="Offline", binding="openai", api_key="test-only",
                               base_url="https://outside.invalid/v1/embeddings",
                               models=[dict(id="offline16", model="offline-test", dimension=16,
                                            supported_dimensions="16", send_dimensions=False)])],
            )
            return data

        attempts = []

        async def probe(_, request):
            attempts.append(request.is_probe)
            assert request.is_probe and request.texts == ["connectivity test"]
            return SimpleNamespace(embeddings=[[1.0] * 16])

        with patch.object(ModelCatalogService, "load", catalog), patch.object(
            _resolve_adapter_class("openai"), "embed", probe
        ):
            assert await current() == new
            cloud = "cloud07"
            model = json.dumps({"profile_id": "offline", "model_id": "offline16"})
            await upload(key, pdf(first), creating=cloud)
            state = entry(cloud)
            assert state["status"] == "error" and attempts == [True]
            progress = state["progress"]
            assert "已阻止资料发送" in progress["error"], progress
            assert progress["error_code"] == "material_permission_denied", progress
            assert progress["retryable"] is False
            assert (await api.get(path+"/"+cloud+"/document-scope",
                                  params={"source_path": key})).status_code == 409
            print("PASS 全局模型变化不替换本机绑定，未授权远端不收正文且正确提示", flush=True)

            switch = await api.post(
                path + "/" + cloud + "/reindex", data={"embedding_model": json.dumps(LOCAL_TERMS_SELECTION)}
            )
            assert switch.status_code == 200, switch.text[:320]
            restored = entry(cloud)
            assert restored["status"] == "ready", str(restored.get("progress"))[:340]
            assert restored["embedding_selection"] == LOCAL_TERMS_SELECTION
            assert attempts == [True]
            assert (await api.get(path + "/" + cloud + "/document-scope",
                                  params={"source_path": key})).status_code == 200
            print("PASS 受阻的远端库显式改用本机模式恢复就绪，原件不重传", flush=True)

def isolated() -> None:
    assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode
    if os.name == "nt":
        platform._syscmd_ver = lambda *a, **k: ("Windows", "Windows", ".".join(
            map(str, sys.getwindowsversion()[:3])
        ))
    for key in list(os.environ):
        if key.endswith(("_API_KEY", "_BASE_URL", "_TOKEN")) or key.startswith("DEEPTUTOR_"):
            del os.environ[key]
    logging.disable(logging.CRITICAL)
    blocked = []
    with tempfile.TemporaryDirectory(prefix="t07-", dir=Path(__file__).parent) as tmp:
        home = Path(tmp).resolve()
        for key in ("HOME", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "DEEPTUTOR_HOME",
                    "TEMP", "TMP", "TMPDIR"):
            os.environ[key] = str(home)
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                          DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true")
        tempfile.tempdir = str(home)
        settings = home / "data/user/settings"
        settings.mkdir(parents=True)
        (settings / "main.yaml").write_text("{}", encoding="utf8")

        def guard(event, args):
            if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto",
                         "socket.gethostbyname", "subprocess.Popen"):
                frame = sys._getframe(1)
                if (event == "socket.connect" and args[1][0] == "127.0.0.1"
                        and frame.f_globals.get("__name__") == "socket"
                        and frame.f_code.co_name in {"_fallback_socketpair", "socketpair"}):
                    return
                blocked.append(event)
                raise AssertionError(event)
            if event == "open" and isinstance(args[0], str):
                path = Path(args[0]).absolute()
                if path.is_relative_to(ROOT / "data") or path.is_relative_to(ROOT.parent / "data"):
                    raise AssertionError("禁止访问已有数据")

        sys.addaudithook(guard)
        sys.path.insert(0, str(ROOT))
        os.chdir(home)
        try:
            asyncio.run(asyncio.wait_for(exercise(home), timeout=125))
        finally:
            os.chdir(ROOT)
    assert not blocked, blocked
    print("PASS 远端网络及子进程尝试次数 0")


if __name__ == "__main__":
    if sys.argv[1:] == ["--isolated"]:
        isolated()
    else:
        unittest.main()
