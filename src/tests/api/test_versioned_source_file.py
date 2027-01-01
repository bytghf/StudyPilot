"""引用校验走实际知识库原文路由，仅隔离原件路径。"""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
import httpx

from deeptutor.api.routers import knowledge
from deeptutor.api.utils import versioned_file
from deeptutor.services.rag.source_pages import SourceRef, public_source
from deeptutor.services.rag.source_visuals import source_url


class SourceFileTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "数学 #1.pdf"
        self.data = b"original-pdf"
        self.source.write_bytes(self.data)
        self.digest = sha256(self.data).hexdigest()
        self.links = public_source(
            SourceRef(
                kb_ref="course",
                document_key=self.source.name,
                source_digest=self.digest,
                page_index=1,
            )
        )
        self.url = self.links["url"]
        self.plain = self.url.split("?", 1)[0]
        self.enterContext(
            patch.object(knowledge, "_resolve_kb_raw_dir", return_value=self.source.parent)
        )
        app = FastAPI()
        app.include_router(knowledge.router, prefix="/api")
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        )

    async def test_original_and_preview_use_the_same_identity(self):
        visual = source_url(
            "course",
            {"source_document_id": self.digest, "source_path": self.source.name, "page_number": 2},
        )
        for url in (self.url, visual, self.links["preview_url"]):
            self.assertEqual(parse_qs(urlsplit(url).query)["source_hash"], [self.digest])
        for url in (self.url, visual):
            self.assertEqual(urlsplit(url).fragment, "page=2")
            response = await self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, self.data)
            self.assertEqual(response.headers["X-Source-Document-ID"], self.digest)
            self.assertIn("no-store", response.headers["Cache-Control"])

    async def test_changed_or_missing_file_does_not_open_the_wrong_version(self):
        self.source.write_bytes(b"new-pdf")
        self.assertEqual((await self.client.get(self.url)).status_code, 409)
        self.assertEqual((await self.client.get(self.plain)).content, b"new-pdf")
        for suffix in ("", "bad", "0" * 63):
            response = await self.client.get(f"{self.plain}?source_hash={suffix}")
            self.assertEqual(response.status_code, 422)
        self.source.unlink()
        self.assertEqual((await self.client.get(self.url)).status_code, 404)

    async def test_range_and_mid_response_replacement(self):
        capture = versioned_file._snapshot
        copies = []

        def replace(source, copy, expected):
            capture(source, copy, expected)
            copies.append(copy)
            source.write_bytes(b"new-pdf")

        with patch.object(versioned_file, "_snapshot", replace):
            response = await self.client.get(self.url, headers={"Range": "bytes=1-3"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, self.data[1:4])
        self.assertFalse(copies[0].exists())
        self.assertEqual((await self.client.get(self.url)).status_code, 409)
