"""公式提取只在上下限和幂次可核对时自动作图。"""
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest

import pymupdf

from deeptutor.core.turn_request import PdfTextSelection
from deeptutor.services.rag.pdf_integral import PowerBounds, evaluate, extract_bounds, render_integral
from deeptutor.services.rag.reader_selection import source_text
from deeptutor.services.rag.source_pages import source_digest


class IntegralExtractionTests(unittest.TestCase):
    def test_labelled_limits(self):
        for lines in (
            ["例题", "下限 a=0，上限 b=2。", "∫ x² dx", "图 2.1 积分区域"],
            ["下限 a=0，上限 b=2，∫ x^2 dx"],
            ["下限0；上限2 ∫ x^{2} dx"],
        ):
            with self.subTest(lines=lines):
                self.assertEqual(evaluate(extract_bounds(lines)), (Fraction(8, 3), Fraction(8, 3)))

    def test_explicit_limits(self):
        for text in ("∫₋₁¹ x³ dx", "∫_-1^1 x^3 dx", "∫_{−1}^{1} x^{3} dx"):
            with self.subTest(text=text):
                self.assertEqual(evaluate(extract_bounds([text])), (0, Fraction(1, 2)))
        self.assertEqual(extract_bounds(["∫₀¹⁰ x⁶ dx"]).canonical(),
                         {"lower": "0", "upper": "10", "power": 6})
        self.assertEqual(evaluate(extract_bounds(["∫_0^0.5 x dx"])), (Fraction(1, 8),) * 2)

    def test_ambiguous_or_incomplete(self):
        for lines in (
            [], ["∫₀² x dx", "∫₀³ x dx"], ["∫₀² x dx", "∬ f dx dy"],
            ["∫₀² x dx", "下限 0，上限 3"], ["下限 0，上限 2", "下一题", "∫ x dx"],
            ["下限 0，上限 2", "∫_0^3 x dx"], ["∫₀₂ x dx"], ["∫02 x dx"],
            ["2", "∫₀² x dx"], ["∫_0^2 x dx", "³"],
            ["∫_0^2 x2 dx"], ["∫_0^2 x₃ dx"], ["∫_0^2 x^ dx"], ["∫_0^2 x^7 dx"],
            ["∫_0^2 x^12 dx"], ["∫_0^2 x**3 dx"], ["∫_0^2 x^2 + x dx"],
            ["∫_0^0 x dx"], ["∫₃² x dx"], ["∫_0^101 x dx"], ["∫_0^1.00001 x dx"],
            ["∫_0^2 x dx + 1"], ["∫_0^{2 x dx"], ["∫₀² x dx；∫_0^2 x dx"],
        ):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                extract_bounds(lines)

    def test_selected_formula_uses_original_code_points(self):
        lines = ["📖 例题", "∫₀² x dx", "下限 0，上限 2", "∫ x² dx", "∫₀³ x dx"]
        text = "\n".join(lines)
        for part, result in (("∫₀² x dx", 2), ("\n下限 0，上限 2\n∫ x² dx\n", Fraction(8, 3)),
                             ("∫₀³ x dx", Fraction(9, 2))):
            with self.subTest(part=part):
                start = text.index(part)
                span = PdfTextSelection(kind="text", page=2, start=start, end=start + len(part))
                self.assertEqual(evaluate(extract_bounds(lines, span)), (result, result))
        with self.assertRaises(ValueError):
            extract_bounds(lines)

    def test_reject_partial_ambiguous_or_missing_selection(self):
        formula = "∫₀² x dx"
        for text, extra in (("2" + formula, 0), (formula + " + 3", 0),
                            ("²\n" + formula, 0), (formula + "\n3", 0),
                            (formula + "\n" + formula, len(formula) + 1), (formula, 1)):
            start = text.index(formula)
            span = PdfTextSelection(kind="text", page=1, start=start, end=start + len(formula) + extra)
            with self.subTest(text=text), self.assertRaises(ValueError):
                extract_bounds(text.split("\n"), span)

    def test_wrong_page_or_manual_mix_rejected(self):
        span = PdfTextSelection(kind="text", page=2, start=0, end=8)
        for page, manual in ((3, None), (2, PowerBounds(lower="0", upper="2", power=1))):
            with self.subTest(page=page), self.assertRaisesRegex(ValueError, "选区"):
                render_integral(None, None, None, page, manual, span)

    def test_detached_power_review_matches_only_the_actual_formula_line(self):
        from deeptutor.services.rag.pdf_integral import UncertainPowerError

        lines = ["📖", "2", "旁栏说明", "∫_0^2 x dx", "例二", "∫_0^3 x dx"]
        risk = frozenset({3})
        whole = "\n".join(lines)
        for i in (3, 5):
            start = whole.index(lines[i])
            span = PdfTextSelection(kind="text", page=2, start=start, end=start + len(lines[i]))
            if i == 3:
                with self.assertRaises(UncertainPowerError):
                    extract_bounds(lines, span, review_lines=risk)
            else:
                self.assertEqual(extract_bounds(lines, span, review_lines=risk).power, 1)
        with self.assertRaises(UncertainPowerError):
            extract_bounds(lines[:4], review_lines=risk)
        self.assertEqual(extract_bounds(["∫_0^2 x^3 dx"], review_lines=frozenset({0})).power, 3)

    def test_native_pdf_layer(self):
        # 真实写入和重读字形，确保上下标在产品文字层中没有被合并成普通数字。
        font = Path(find_spec("matplotlib").origin).parent / "mpl-data/fonts/ttf/DejaVuSans.ttf"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "raw").mkdir()
            pdf = root / "raw" / "math.pdf"
            with pymupdf.open() as doc:
                doc.new_page()
                for text in ("∫₀² x dx", "∫_0^2 x^2 dx", "∫₀² x2 dx"):
                    doc.new_page().insert_text((72, 72), text, fontname="Fixture", fontfile=str(font))
                doc.save(pdf)
            digest = source_digest(pdf)

            def parse(page):
                data = source_text(root, pdf.name, digest, page)
                return extract_bounds([line["text"] for line in data["lines"]])

            self.assertEqual(evaluate(parse(2)), (2, 2))
            self.assertEqual(evaluate(parse(3)), (Fraction(8, 3),) * 2)
            with self.assertRaises(ValueError):
                parse(4)
