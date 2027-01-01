"""纯图 PDF 的本机建库、目录核验与框选。全部为原创样例，真实接口，禁止联网。"""
from __future__ import annotations

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve()


class ScanScopeTests(unittest.TestCase):
    def test_pure_scan_scope(self):
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--isolated"],
            check=True, cwd=HERE.parents[2], timeout=150,
        )


async def exercise(home: Path) -> None:
    import httpx
    from fastapi import FastAPI
    import pymupdf

    from deeptutor.api.routers import knowledge as kb
    from deeptutor.runtime.isolated_worker import IsolatedWorkerError
    from deeptutor.runtime.worker_tasks import extract_document_to_markdown
    from deeptutor.services.embedding.config import LOCAL_TERMS_SELECTION
    from deeptutor.services.material_access import MaterialDenied
    from deeptutor.services.parsing import ParserError
    from deeptutor.services.parsing.engines.text_only import engine
    from deeptutor.services.parsing.service import ParseService
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.rag.pipelines.llamaindex.document_loader import _PDF_OCR_FALLBACK_ENGINE
    from deeptutor.services.session.material_context import collect_documents, resolve_reader_selection
    from deeptutor.utils.document_extractor import EmptyDocumentError

    root = get_path_service().get_knowledge_bases_root()
    assert root.resolve().is_relative_to(home)
    app = FastAPI()
    app.include_router(kb.router)
    model = json.dumps(LOCAL_TERMS_SELECTION)
    name = "scan.pdf"

    def sample(kind: str, label="A to B") -> bytes:
        with pymupdf.open() as doc, pymupdf.open() as paper:
            for n in (1, 2):
                page = doc.new_page(width=254, height=320)
                if kind == "scan":
                    image = paper.new_page(width=254, height=320)
                    image.insert_text((40, 80), f"Page {n} - {label}")
                    image.draw_line((46, 96), (128, 96), color=(0, 0, 1))
                    page.insert_image(page.rect, stream=image.get_pixmap().tobytes("png"))
                    assert page.get_images() and not page.get_text().strip()
                elif kind == "text":
                    page.insert_text((40, 80), f"Reference page {n}")
            return doc.tobytes(no_new_id=True)

    other, blank = sample("text"), sample("blank")
    # 每个场景用不同的原件，避免已解析的缓存跳过 OCR 回退测试。
    variants = {k: sample("scan", k) for k in ("pureimages", "mixedimages", "ocrmissing", "ocrempty")}
    force_ocr = {variants[k]: k for k in ("ocrmissing", "ocrempty")}
    fallback_calls = []

    def local_extract(task, src, dest, *, kwargs):
        # 使用同一个文本提取函数，只替代独立进程及其异常传递。
        assert task == "deeptutor.runtime.worker_tasks:extract_document_to_markdown"
        assert all(Path(x).resolve().is_relative_to(home) for x in (src, dest))
        if Path(src).read_bytes() in force_ocr:
            raise IsolatedWorkerError(f"{Path(src).name}: no extractable text", remote_type="EmptyDocumentError")
        try:
            return extract_document_to_markdown(src, dest, **kwargs)
        except EmptyDocumentError as exc:
            raise IsolatedWorkerError(str(exc), remote_type=type(exc).__name__) from exc

    parse = ParseService._parse

    def offline(self, source, *, engine=None, **kwargs):
        if engine != _PDF_OCR_FALLBACK_ENGINE:
            return parse(self, source, engine=engine, **kwargs)
        case = force_ocr[Path(source).read_bytes()]
        fallback_calls.append(case)
        if case == "ocrmissing":
            raise ParserError("Local OCR parser isn't installed")
        return SimpleNamespace(engine=engine, parser_signature="empty-ocr", markdown="",
                               blocks=[], asset_dir=None, source_hash=None)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://test", trust_env=False) as api:
        async def create(db, files):
            response = await api.post(
                "/knowledge-bases", data={"name": db, "rag_provider": "llamaindex",
                                          "embedding_model": model, "rel_paths": list(files)},
                files=[("files", (key, body, "application/pdf")) for key, body in files.items()],
            )
            assert response.status_code == 200, response.text[:250]
            return kb._load_kb_entry_or_404(kb.get_kb_manager(), db)["status"]

        async def check(db, *, mixed=False):
            scan = variants[db]
            digest = sha256(scan).hexdigest()
            files = {name: scan, "control.pdf": other} if mixed else {name: scan}
            status = await create(db, files)
            url = f"/knowledge-bases/{db}"
            info = {"source_path": name}
            page = {**info, "source_hash": digest, "page": 2}
            scope = {**info, "source_hash": digest, "kb_name": db}

            async def current(expected):
                result = await api.get(url + "/document-scope", params=info)
                assert result.status_code == expected, (db, result.status_code, result.text[:200])
                if expected == 200:
                    assert all(result.json().get(k) == v for k, v in scope.items())

            quality = (await api.get(url + "/pdf-quality", params=info)).raise_for_status().json()
            first = await api.get(url + "/document-scope", params=info)
            print(db, status, quality["index_status"], first.status_code, flush=True)
            assert status == "ready" and quality["index_status"] == "ready"
            assert [(p["status"], p["indexed"]) for p in quality["pages"]] == [("no_text", False)] * 2
            await current(200)

            area = {"kind": "region", "page": 2, "rect": [0.05, 0.1, 0.95, 0.5]}
            preview = await api.get(url + "/source-page", params={**page, "region": "0.05,0.1,0.95,0.5"})
            assert preview.status_code == 200 and preview.headers["X-Source-Page-Count"] == "2"
            material = collect_documents({"knowledge_bases": [db],
                                          "kb_document_scope": {**scope, "selection": area}}, chat=True)
            excerpt, image, mime = resolve_reader_selection(material, scope, area)
            assert not excerpt and image and image == preview.content and mime == preview.headers["content-type"]

            # 局部校正只服务本机全文查找，不得悄悄写回聊天文字层。
            local = (await api.get(url + "/pdf-local-text", params=page)).raise_for_status().json()
            token = "LOCALSCAN724"
            (await api.post(url + "/pdf-local-text", json={**page, "revision": local["revision"],
                                                           "text": token})).raise_for_status()
            found = await api.post(url + "/pdf-local-search", json={**info, "source_hash": digest,
                                                                   "query": token})
            assert [m["page"] for m in found.raise_for_status().json()["matches"]] == [2]
            source = await api.get(url + "/source-text", params=page)
            assert not source.raise_for_status().json()["lines"]
            with unittest.TestCase().assertRaises(MaterialDenied):
                resolve_reader_selection(material, scope, {"kind": "text", "page": 2, "start": 0, "end": 3})
            await current(200)
            assert resolve_reader_selection(material, scope, area)[1] == preview.content

            raw, catalog = kb._active_pdf_catalog(db)
            assert all(p.resolve().is_relative_to(home) for p in (raw, catalog))
            previous = catalog.read_bytes()
            saved = json.loads(previous)
            rows = [r for r in saved["pages"] if r["document_key"] == name]
            rest = [r for r in saved["pages"] if r["document_key"] != name]
            assert sorted(r["page_index"] for r in rows) == [0, 1]
            assert all(r["page_status"] == "needs_ocr" and r["source_digest"] == digest for r in rows)
            try:
                for broken in ([], rows[:1], rows[1:],
                               [{k: v for k, v in r.items() if k != "page_count"} for r in rows],
                               [{**r, "visual_status": "unknown"} for r in rows],
                               [*rows, {**rows[0], "page_status": "searchable"}],
                               [{**rows[0], "source_digest": "a"*64}, rows[1]],
                               [rows[0], {**rows[1], "page_status": "unlocated"}]):
                    catalog.write_text(json.dumps({**saved, "pages": rest + broken}), encoding="utf8")
                    await current(409)
                catalog.unlink()
                await current(409)
            finally:
                catalog.write_bytes(previous)
            await current(200)
            target = raw / name
            assert target.read_bytes() == scan
            try:
                target.write_bytes(other)
                await current(409)
                assert (await api.get(url + "/source-page", params=page)).status_code == 422
                with unittest.TestCase().assertRaises(MaterialDenied):
                    resolve_reader_selection(material, scope, area)
            finally:
                target.write_bytes(scan)
            await current(200)
            print("PASS", db, "当前目录、框选、校正、冲突及换版拒绝", flush=True)

        with patch.object(engine, "run_in_isolated_process_sync", local_extract), \
                patch.object(ParseService, "_parse", offline), \
                patch("deeptutor.services.embedding.client._resolve_adapter_class",
                      side_effect=AssertionError("不允许外部适配器")) as external:
            await check("pureimages")
            await check("mixedimages", mixed=True)
            await check("ocrmissing")
            await check("ocrempty")
            assert fallback_calls == ["ocrmissing", "ocrempty"], fallback_calls
            for db, body in (("blankpages", blank), ("damaged", b"%PDF-1.4\ninvalid\n")):
                status = await create(db, {name: body})
                result = await api.get(f"/knowledge-bases/{db}/document-scope", params={"source_path": name})
                assert result.status_code == 409
                assert status == "error", (db, status)
                print("PASS", db, "不可用文件拒绝选择")
            assert not external.called


if __name__ == "__main__":
    if sys.argv[1:] == ["--isolated"]:
        # 复用本机索引测试的临时用户、文件访问限制和网络审计。
        spec = importlib.util.spec_from_file_location("scan_test_home", HERE.with_name("test_local_terms.py"))
        harness = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(harness)
        harness.exercise = exercise
        harness.isolated()
    else:
        unittest.main()
