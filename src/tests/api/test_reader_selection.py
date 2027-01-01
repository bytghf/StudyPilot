"""01.2 在临时样本中核对文字层、选择位置和裁剪像素。"""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
import httpx
import pymupdf

from deeptutor.api.routers import knowledge
from deeptutor.services.rag import reader_selection as reader


class ReaderSelectionTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.kb = Path(temp.name) / "kb"
        self.pdf = self.kb / "raw" / "讲义 甲.pdf"
        self.pdf.parent.mkdir(parents=True)
        self.digest = self.make_pdf()
        self.resolve = self.enterContext(
            patch.object(knowledge, "_resolve_kb_raw_dir", return_value=self.pdf.parent)
        )
        app = FastAPI()
        app.include_router(knowledge.router, prefix="/api")
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        )

    def make_pdf(self, title="Cover"):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((10, 30), title)
            sheet = pdf.new_page(width=200, height=100)
            sheet.insert_text((10, 20), "Green 18")
            sheet.insert_text((10, 50), "第二题", fontname="china-s")
            sheet.insert_text((10, 80), "Other 27")
            sheet = pdf.new_page(width=200, height=100)
            sheet.insert_text((10, 20), "Turn")
            sheet.draw_rect((110, 60, 190, 90), fill=(1, 0, 0))
            sheet.set_rotation(90)
            pdf.new_page(width=120, height=100).draw_circle((20, 30), 10, fill=(0, 0, 1))
            data = pdf.tobytes()
        self.pdf.write_bytes(data)
        return sha256(data).hexdigest()

    def build(self, **selection):
        return reader.build_selection(self.kb, self.pdf.name, self.digest, selection)

    async def layer(self, page, **changes):
        params = {"source_path": self.pdf.name, "source_hash": self.digest, "page": page}
        return await self.client.get(
            "/api/knowledge-bases/kb/source-text", params={**params, **changes}
        )

    async def test_api_and_build_agree_across_lines(self):
        response = await self.layer(2)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(response.headers["x-source-document-id"], self.digest)
        self.assertEqual(response.headers["x-source-page-count"], "4")
        layer = response.json()
        self.assertEqual(layer["source_hash"], self.digest)
        self.assertEqual((layer["page"], layer["page_count"]), (2, 4))
        self.assertEqual([line["text"] for line in layer["lines"]], ["Green 18", "第二题", "Other 27"])
        self.assertEqual(self.build(kind="text", page=2, start=6, end=12), ("18\n第二题", None, None))
        self.assertEqual((await self.layer(4)).json()["lines"], [])
        with self.assertRaises(ValueError):
            self.build(kind="text", page=4, start=0, end=1)

    async def test_rotated_coordinates_match_rendered_pixels(self):
        line, = (await self.layer(3)).json()["lines"]
        x0, y0, x1, y1 = line["rect"]
        self.assertTrue(0.7 < x0 < x1 <= 1 and 0 < y0 < y1 < 0.3)
        _, ink, _ = self.build(kind="region", page=3, rect=line["rect"])
        self.assertLess(min(pymupdf.Pixmap(ink).samples), 100)
        text, data, mime = self.build(kind="region", page=3, rect=[0.2, 0.6, 0.3, 0.8])
        self.assertEqual((text, mime), ("", "image/png"))
        cropped = pymupdf.Pixmap(data)
        self.assertEqual((cropped.width, cropped.height), (40, 160))
        self.assertEqual(cropped.pixel(20, 80), (255, 0, 0))

    async def test_denied_missing_wrong_or_changed_file(self):
        for field in [{"source_path": "../a.pdf"}, {"source_path": "bad.pdf"},
                      {"source_hash": "0" * 64}, {"source_hash": ""}]:
            self.assertEqual((await self.layer(1, **field)).status_code, 422)
        self.assertEqual((await self.layer(5)).status_code, 422)
        with patch.object(reader, "_sha256_file", side_effect=[self.digest, "0" * 64]):
            self.assertEqual((await self.layer(1)).status_code, 422)
        new_hash = self.make_pdf("Replacement")
        self.assertEqual((await self.layer(1)).status_code, 422)
        self.assertEqual((await self.layer(1, source_hash=new_hash)).status_code, 200)
        for selection in [dict(kind="text", start=0, end=2), dict(kind="region", rect=[0, 0, 1, 1])]:
            with self.assertRaises(ValueError):
                self.build(page=1, **selection)
        self.resolve.side_effect = HTTPException(status_code=403)
        self.assertEqual((await self.layer(1)).status_code, 403)

    async def test_only_exact_selections_are_accepted(self):
        valid = dict(kind="text", page=2, start=0, end=3)
        for extra in [
            {"page": True}, {"start": 0.0}, {"start": -2}, {"end": 0}, {"end": 1234},
            {"start": 8, "end": 9}, {"text": "injected"}, {"kind": "image"}, {"page": "1"},
        ]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.build(**{**valid, **extra})
        for rect in [
            [True, 0, 1, 1], [0, 0, 0, 0.5], [0, -1, 1, 1], [0, 1, 2],
            [0, 0, float("nan"), 1], [0, 0, 1, float("inf")], [0, 0, "1", 1],
        ]:
            with self.subTest(rect=rect), self.assertRaises(ValueError):
                self.build(kind="region", page=2, rect=rect)

    async def test_codepoints_and_size_limits(self):
        with patch.object(reader, "source_text", return_value={"lines": [{"text": "山🌳" + "田" * 3000}]}):
            self.assertEqual(self.build(kind="text", page=2, start=1, end=2)[0], "🌳")
            self.assertEqual(len(self.build(kind="text", page=2, start=0, end=3000)[0]), 3000)
            with self.assertRaises(ValueError):
                self.build(kind="text", page=2, start=0, end=3001)
        with patch.object(reader, "MAX_LINES", 2):
            self.assertEqual((await self.layer(2)).status_code, 422)
        with patch.object(reader, "MAX_PAGE_CHARS", 8):
            self.assertEqual((await self.layer(2)).status_code, 422)