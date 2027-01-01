"""仅使用原创字形，核对选中文字与裁框的独立性。"""
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pymupdf
from PIL import Image

from deeptutor.services.rag.reader_selection import _page_lines, build_selection, source_text


def _pair(page, *, offset=-8, gap=0.2, size=9, number_first=False, text="2"):
    x = 60 + pymupdf.get_text_length("f = x", fontsize=14) + gap
    pair = [((60, 100), "f = x", 14, (1, 0, 0)), ((x, 100 + offset), text, size, (0, 0, 1))]
    for pos, label, font, color in reversed(pair) if number_first else pair:
        page.insert_text(pos, label, fontsize=font, color=color)


class ReaderReviewRectTests(unittest.TestCase):
    def test_baseline_shift_inside_one_line_or_split(self):
        for shift, first, count in ((-5, False, 1), (4, False, 1), (-8, False, 2), (4, True, 2)):
            with self.subTest(shift=shift, first=first), pymupdf.open() as doc:
                page = doc.new_page()
                _pair(page, offset=shift, number_first=first)
                rows = _page_lines(page)
                self.assertEqual(len(rows), count)
                box = rows[0]["review_rect"]
                for row in rows:
                    self.assertEqual(row["review_rect"], box)
                    self.assertTrue(0 <= box[0] <= row["rect"][0] < row["rect"][2] <= box[2] <= 1)
                    self.assertTrue(0 <= box[1] <= row["rect"][1] < row["rect"][3] <= box[3] <= 1)

    def test_embedded_base_in_integral(self):
        font = Path(find_spec("matplotlib").origin).parent / "mpl-data/fonts/ttf/DejaVuSans.ttf"
        with pymupdf.open() as doc:
            page = doc.new_page()
            left = "∫_0^2 x"
            x = 60 + pymupdf.Font(fontfile=str(font)).text_length(left, fontsize=16)
            for pos, text, size in [((60, 100), left, 16), ((x+7, 100), " dx", 16), ((x+.3, 94), "2", 10)]:
                page.insert_text(pos, text, fontsize=size, fontname="Fixture", fontfile=str(font))
            by_text = {row["text"]: row for row in _page_lines(page)}
            self.assertEqual(by_text[left + " dx"]["review_rect"], by_text["2"]["review_rect"])

    def test_direction_roundoff_but_not_sloped_or_vertical(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            _pair(page)
            original = page.get_text

            def with_direction(*args, **kwargs):
                result = original(*args, **kwargs)
                for block in result["blocks"]:
                    for line in block["lines"]:
                        line["dir"] = (1.0, dy)
                        line["wmode"] = vertical
                return result

            with patch.object(page, "get_text", with_direction):
                for dy, vertical, include in ((4e-6, 0, True), (-4e-6, 0, True), (.02, 0, False), (0, 1, False)):
                    with self.subTest(dy=dy, vertical=vertical):
                        self.assertEqual("review_rect" in _page_lines(page)[0], include)

    def test_no_guess_for_inconclusive_layout(self):
        for args in (dict(offset=0), dict(size=14), dict(gap=12), dict(offset=12), dict(text="a")):
            with self.subTest(args=args), pymupdf.open() as doc:
                page = doc.new_page()
                _pair(page, **args)
                self.assertFalse(any("review_rect" in row for row in _page_lines(page)))

    def test_manual_review_when_two_candidates_compete(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            _pair(page)
            x = 60 + pymupdf.get_text_length("f = x", fontsize=14) + .2
            page.insert_text((x, 104), "3", fontsize=9)
            rows = _page_lines(page)
            self.assertEqual({row["text"] for row in rows}, {"f = x", "2", "3"})
            for row in rows:
                self.assertIsNone(row["review_rect"])

    def test_ambiguous_pair_blocks_a_partial_box_for_the_entire_line(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            expression = "x    +    y"
            page.insert_text((60, 100), expression, fontsize=14)
            x = 60 + pymupdf.get_text_length("x", fontsize=14) + .2
            y = 60 + pymupdf.get_text_length(expression, fontsize=14) + .2
            page.insert_text((y, 92), "4", fontsize=9)
            page.insert_text((x, 92), "2", fontsize=9)
            page.insert_text((x, 104), "3", fontsize=9)
            rows = _page_lines(page)
            self.assertEqual({row["text"] for row in rows}, {expression, "4", "2", "3"})
            for row in rows:
                self.assertIsNone(row["review_rect"])

    def test_manual_review_when_a_digit_matches_two_bases(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            x = 60 + pymupdf.get_text_length("x", fontsize=14) + .2
            page.insert_text((60, 100), "x", fontsize=14)
            page.insert_text((60, 87), "y", fontsize=14)
            page.insert_text((x, 92), "2", fontsize=9)
            rows = _page_lines(page)
            self.assertEqual(len(rows), 2)
            for row in rows:
                self.assertIsNone(row["review_rect"])

    def test_do_not_extend_review_to_text_sharing_a_digit_line(self):
        for ambiguous in (False, True):
            with self.subTest(ambiguous=ambiguous), pymupdf.open() as doc:
                page = doc.new_page()
                _pair(page, text="2 separate text")
                if ambiguous:
                    x = 60 + pymupdf.get_text_length("f = x", fontsize=14) + .2
                    page.insert_text((x, 104), "3", fontsize=9)
                rows = {row["text"]: row for row in _page_lines(page)}
                self.assertNotIn("review_rect", rows["2 separate text"])
                box = rows["f = x"]["review_rect"]
                if ambiguous:
                    self.assertIsNone(box)
                else:
                    self.assertLess(box[2], rows["2 separate text"]["rect"][2])

    def test_normal_text_does_not_need_a_second_geometry_pass(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((60, 100), "x2 + y3 = 13")
            with patch.object(page, "get_text", wraps=page.get_text) as getter:
                rows = _page_lines(page)
                self.assertEqual(getter.call_count, 1)
            self.assertEqual(set(rows[0]), {"text", "rect"})

    def test_skip_extra_geometry_and_keep_original_page_limit(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            spans = [{"text": "x" * 20000, "size": 14}, {"text": "2", "size": 9}]
            line = {"bbox": (30, 40, 290, 60), "spans": spans}
            data = {"blocks": [{"lines": [line]}]}
            with patch.object(page, "get_text", return_value=data) as getter:
                rows = _page_lines(page)
                self.assertEqual(getter.call_count, 1)
                self.assertEqual(rows[0]["text"], "x" * 20000 + "2")
                self.assertNotIn("review_rect", rows[0])
                spans[0]["text"] = "x" * 100000
                with self.assertRaisesRegex(ValueError, "文字过多"):
                    _page_lines(page)
                self.assertEqual(getter.call_count, 2)

    def test_reject_oversized_box_on_a_small_page(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=130, height=130)
            _pair(page)
            rows = _page_lines(page)
            self.assertEqual(len(rows), 2)
            for row in rows:
                self.assertIsNone(row["review_rect"])

    def test_rotation_crop_and_unchanged_text_offsets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "raw").mkdir()
            pdf = root / "raw" / "check.pdf"
            with pymupdf.open() as doc:
                doc.new_page()
                for angle in (0, 90, 180, 270):
                    page = doc.new_page(width=400, height=500)
                    _pair(page, text="12")
                    page.insert_text((60, 127), "Separate exercise", fontsize=14, color=(0, 1, 0))
                    page.set_cropbox(pymupdf.Rect(24, 30, 385, 475))
                    page.set_rotation(angle)
                doc.save(pdf)
            digest = sha256(pdf.read_bytes()).hexdigest()
            with pymupdf.open(pdf) as doc:
                for number in range(2, 6):
                    with self.subTest(page=number):
                        rows = source_text(root, pdf.name, digest, number)["lines"]
                        with patch("deeptutor.services.rag.reader_selection._add_review_rects"):
                            self.assertEqual([{k: v for k, v in row.items() if k != "review_rect"}
                                              for row in rows], _page_lines(doc[number-1]))
                        self.assertNotIn("review_rect", rows[-1])
                        pos = "\n".join(row["text"] for row in rows).index("f = x")
                        span = dict(kind="text", page=number, start=pos, end=pos+5)
                        self.assertEqual(build_selection(root, pdf.name, digest, span), ("f = x", None, None))
                        box = rows[0]["review_rect"]
                        with self.assertRaises(ValueError):
                            build_selection(root, pdf.name, digest, dict(span, review_rect=box))
                        area = dict(kind="region", page=number, rect=box)
                        _, raw, mime = build_selection(root, pdf.name, digest, area)
                        self.assertEqual(mime, "image/png")
                        with Image.open(BytesIO(raw)) as image:
                            colors = set(image.convert("RGB").getdata())
                        self.assertIn((255, 0, 0), colors)
                        self.assertIn((0, 0, 255), colors)
                        self.assertNotIn((0, 255, 0), colors)
            with self.assertRaises(ValueError):
                source_text(root, pdf.name, "0"*64, 2)
