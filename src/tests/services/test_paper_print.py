"""在临时内存中核对纸质试卷与解析，不访问账户、题库或远端。"""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from itertools import islice
import re
import unittest

from pypdf import PdfReader

from deeptutor.services.practice.paper_print import _INNER, _Text, render_paper
from deeptutor.services.practice.papers import example


def _sheet(**item):
    row = dict(
        number="1", kind="解答题", points=6.5,
        question="给出一个能区分队列和栈的例子。\n请注明顺序。",
        answer="甲先出，乙后出。", explanation="队列先进先出。栈后进先出。",
        topic="不应显示的考点", chapter="不应显示的章节", page=1,
    )
    return dict(
        subject="408", title="原创复习练习", year=2027, total=6.5,
        items=[{**row, **item}],
    )


def _read(paper, solutions=False):
    pdf = render_paper(paper, solutions=solutions)
    assert pdf.startswith(b"%PDF-")
    return PdfReader(BytesIO(pdf), strict=True)


def _flat(text):
    return re.sub(r"\s+", "", text)


class PaperPrintTest(unittest.TestCase):
    def test_a4_paper_has_no_answer_and_solutions_retain_prompt(self):
        paper = _sheet()
        item = paper["items"][0]
        for solutions in (False, True):
            pdf = _read(paper, solutions)
            self.assertEqual(len(pdf.pages), 1)
            page = pdf.pages[0]
            self.assertAlmostEqual(float(page.mediabox.width), 210 / 25.4 * 72, places=2)
            self.assertAlmostEqual(float(page.mediabox.height), 297 / 25.4 * 72, places=2)
            text = _flat(page.extract_text())
            self.assertIn("第1页/共1页", text)
            self.assertIn(_flat(item["question"]), text)
            self.assertIn("满分6.5分", text)
            self.assertNotIn("不应显示", text)
            for field in ("answer", "explanation"):
                self.assertEqual(item[field] in text, solutions)
            for word in ("参考答案", "解题步骤", "评分参考"):
                self.assertEqual(word in text, solutions)
            for word in ("姓名", "日期", "作答"):
                self.assertEqual(word in text, not solutions)

    def test_all_original_lessons_and_symbols(self):
        for subject in ("408", "math1", "math2"):
            paper = example(subject, 2027)
            paper["total"] = sum(x["points"] for x in paper["items"])
            for solutions in (False, True):
                with self.subTest(subject=subject, solutions=solutions):
                    doc = _read(paper, solutions)
                    text = _flat("".join(p.extract_text() for p in doc.pages))
                    self.assertNotIn("\ufffd", text)
                    for row in paper["items"]:
                        self.assertIn(_flat(row["question"]), text)
                        if solutions:
                            self.assertIn("参考答案" + _flat(row["answer"]), text)
                            self.assertIn("解题步骤" + _flat(row["explanation"]), text)

    def test_unicode_and_literal_input(self):
        question = r"∫ π x⁶ 2¹⁵ ₁ ∞ √ ∈ ≠ ≤ ≥ − → ∇ Δ <b>示例</b> & (A) \0"
        page = _read(_sheet(question=question)).pages[0]
        self.assertIn(_flat(question), _flat(page.extract_text()))
        self.assertFalse(page.get("/Annots"))

    def test_small_units_wrap_together_and_exact_fit_stays(self):
        fonts = _Text()
        size = 11.2

        def width(value):
            return sum(fonts.glyph(c)[1] * size for c in value)

        for part in ("192.0.2.80/29", "10.13.24.57", "（5 分）", "（5分）",
                     "(6.5 分)", "（各 2 分）", "A-C-D-F"):
            with self.subTest(part=part):
                text = "给定" + part
                self.assertEqual(list(fonts.wrap(text, size, width(text))), [text])
                self.assertEqual(list(fonts.wrap(text, size, width(text)-0.1)), ["给定", part])
                pair = part + "，" + part
                self.assertEqual(list(fonts.wrap(pair, size, width(part+"，"))), [part+"，", part])

    def test_too_wide_runs_always_make_progress(self):
        fonts = _Text()
        for text, width in (("A-C-D-F", 0.1), ("192.0.2.80/29", 26), ("（5分）", 12),
                            ("A-"*6000+"F", 154), ("X"*1800, 70)):
            with self.subTest(length=len(text), width=width):
                pieces = list(islice(fonts.wrap(text, 11.2, width), len(text)+1))
                self.assertTrue(all(pieces))
                self.assertEqual("".join(pieces), text)
                for part in pieces:
                    measured = sum(fonts.glyph(c)[1] * 11.2 for c in part)
                    self.assertTrue(measured <= width + 0.01 or len(part) == 1)

    def test_pdf_keeps_address_mark_and_short_path_on_one_line(self):
        fonts = _Text()

        def near_end(part, size, width):
            # 按实际嵌入字体填至行尾，让标记的前半段能放下，后半段放不下。
            span = sum(fonts.glyph(c)[1] * size for c in part)
            copies = int((width - span / 2) / (fonts.glyph("甲")[1] * size))
            return "甲" * copies + part + "。"

        pieces = ["192.0.2.80/29", "（5 分）", "A-C-D-F"]
        prompt = "\n".join(near_end(p, 11.2, _INNER) for p in pieces[:2])
        explanation = near_end(pieces[2], 10.6, _INNER-64)
        paper = _sheet(question=prompt, explanation=explanation)
        for solutions in (False, True):
            text = _read(paper, solutions).pages[0].extract_text()
            self.assertIn(_flat(prompt), _flat(text))
            self.assertEqual(_flat(explanation) in _flat(text), solutions)
            for marker in pieces if solutions else pieces[:2]:
                self.assertTrue(any(marker in line for line in text.splitlines()), marker)

    def test_long_question_and_solution_continue_without_loss(self):
        lines = [f"第{i}步，核对当前地址。" for i in range(1, 98)]
        stems = [f"条件{i}给出页框号。" for i in range(1, 92)]
        paper = _sheet(question="\r\n".join(stems), explanation="\n".join(lines))
        doc = _read(paper, True)
        self.assertGreater(len(doc.pages), 4)
        text = ""
        for number, page in enumerate(doc.pages, 1):
            chunk = _flat(page.extract_text())
            self.assertIn(f"第{number}页/共{len(doc.pages)}页", chunk)
            if number > 1:
                self.assertIn("第1题（续）", chunk)
            text += chunk
        for fragment in stems + lines:
            self.assertEqual(text.count(fragment), 1)
        self.assertEqual(text.count("评分参考"), 1)

    def test_no_solution_required_for_paper_only(self):
        for missing in ("answer", "explanation"):
            paper = _sheet(**{missing: ""})
            self.assertEqual(len(_read(paper).pages), 1)
            with self.assertRaisesRegex(ValueError, "答案或解析"):
                render_paper(paper, solutions=True)

    def test_unprintable_text_and_inline_key_are_rejected(self):
        for value in ("页内\x00偏移", "ABC\u202e", "例 \U0001f642", "�", "问题\n【答案】A",
                      "原题\n  参考答案：B", "问题\n解析: 步骤一", "原题【答案】C"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                render_paper(_sheet(question=value))

    def test_invalid_sealed_or_oversize_input(self):
        paper = _sheet()
        for changes in ({"sealed": True}, {"subject": "other"}, {"total": 6}, {"total": "nan"},
                        {"items": []}, {"items": paper["items"] * 2, "total": 13},
                        {"items": paper["items"] * 201}, {"title": "题" * 161}):
            with self.assertRaises(ValueError):
                render_paper({**paper, **changes})
        with self.assertRaisesRegex(ValueError, "超过 200 页"):
            render_paper(_sheet(question="测试\n" * 9000))
        with self.assertRaises(ValueError):
            render_paper(paper, solutions="false")

    def test_parallel_calls_keep_solutions_separate(self):
        def task(index):
            token = f"保密答案{index}号"
            page = _read(_sheet(answer=token), index % 2 == 0).pages[0]
            return _flat(page.extract_text())

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(task, range(8)))
        for index, text in enumerate(results):
            expected = [f"保密答案{index}号"] if index % 2 == 0 else []
            self.assertEqual(re.findall(r"保密答案\d+号", text), expected)


if __name__ == "__main__":
    unittest.main()
