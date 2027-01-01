"""从同一版原件取得 PDF 图片和含封面的总页数。"""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
import httpx
import pymupdf

from deeptutor.api.routers import knowledge
from deeptutor.services.rag import source_visuals


class SourcePageCountTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "kb" / "raw" / "讲义 #1.pdf"
        self.source.parent.mkdir(parents=True)
        self.digest = self.make_pdf(3)
        self.resolve = self.enterContext(
            patch.object(knowledge, "_resolve_kb_raw_dir", return_value=self.source.parent)
        )
        app = FastAPI()
        app.include_router(knowledge.router, prefix="/api")
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        )

    def make_pdf(self, count):
        with pymupdf.open() as pdf:
            for index in range(count):
                page = pdf.new_page(width=160, height=100)
                page.insert_text((15, 18), f"Page {index}" if index else "Cover")
            data = pdf.tobytes()
        self.source.write_bytes(data)
        return sha256(data).hexdigest()

    async def get_page(self, page, **overrides):
        params = {"source_path": self.source.name, "page": page, "source_hash": self.digest}
        return await self.client.get(
            "/api/knowledge-bases/kb/source-page", params={**params, **overrides}
        )

    def assert_rejected(self, response, status=422):
        self.assertEqual(response.status_code, status)
        self.assertNotIn("x-source-document-id", response.headers)
        self.assertNotIn("x-source-page-count", response.headers)

    async def test_cover_last_page_and_region_share_total_and_digest(self):
        with patch.object(pymupdf, "open", wraps=pymupdf.open) as opened:
            cover = await self.get_page(1)
            opened.assert_called_once_with(self.source)
        last = await self.get_page(3)
        crop = await self.get_page(2, region="0,0,0.5,0.5")
        for response in (cover, last, crop):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["x-source-page-count"], "3")
            self.assertEqual(response.headers["x-source-document-id"], self.digest)
            self.assertEqual(response.headers["cache-control"], "private, no-store")
            self.assertEqual(response.headers["content-type"], "image/png")
        self.assertNotEqual(cover.content, last.content)

    async def test_replacement_requires_new_digest_even_for_same_page(self):
        current = self.make_pdf(1)
        self.assert_rejected(await self.get_page(1))
        new = await self.get_page(1, source_hash=current)
        self.assertEqual(new.status_code, 200)
        self.assertEqual(new.headers["x-source-document-id"], current)
        self.assertEqual(new.headers["x-source-page-count"], "1")

    async def test_reject_version_change_during_render(self):
        with patch.object(source_visuals, "_sha256_file", side_effect=[self.digest, "0" * 64]):
            self.assert_rejected(await self.get_page(1))

    async def test_invalid_page_missing_file_and_denied_access(self):
        for page in (0, 4):
            self.assert_rejected(await self.get_page(page))
        self.assert_rejected(await self.get_page(1, source_path="missing.pdf"))
        self.resolve.side_effect = HTTPException(status_code=403)
        self.assert_rejected(await self.get_page(1), status=403)
