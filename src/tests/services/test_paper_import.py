"""本地拆题回归。只在内存生成原创样卷，不接入题库或外部解析器。"""

import io
import unittest

from deeptutor.services.practice.paper_import import MAX_BYTES, preview_paper


def _text(source: str) -> dict:
    return preview_paper("原创.txt", source.encode("utf-8"))


def _pdf(*pages: list[str], password: str | None = None) -> bytes:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen.canvas import Canvas

    stream = io.BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    canvas = Canvas(stream, pagesize=(520, 800), encrypt=password)
    for lines in pages:
        canvas.setFont("STSong-Light", 12)
        for i, line in enumerate(lines):
            canvas.drawString(25, 760 - i * 20, line)
        if not lines:
            # 无文字层，只有矢量图。
            canvas.rect(20, 80, 200, 100)
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


class PaperImportTest(unittest.TestCase):
    def test_csv_chinese_bom_and_multiline_choices(self):
        source = (
            "题号,题型,分值,章节,考点,题干,答案,解析,页码\r\n"
            '1,选择题,2分,操作系统,分页,"每页 1 KiB, 偏移位数？\nA. 10\nB. 11",A,2 的 10 次方,3\r\n'
        )
        view = preview_paper("A.CSV", source.encode("utf-8-sig"))
        self.assertEqual(view["warnings"], [])
        self.assertEqual(view["pages"], 3)
        self.assertEqual(view["items"], [{
            "number": "1", "kind": "选择题", "points": 2.0, "chapter": "操作系统", "topic": "分页",
            "question": "每页 1 KiB, 偏移位数？\nA. 10\nB. 11", "answer": "A",
            "explanation": "2 的 10 次方", "page": 3,
        }])

    def test_csv_english_optional_metadata_and_missing_values(self):
        view = preview_paper("a.csv", (
            "number,kind,points,chapter,topic,question,answer,explanation,page,A,B\n"
            "01,,2.5,计网,序号空间,3 位可用几个序号？,B,2 的 3 次方,2,六个,八个\n"
            ",,NaN,,,,,,,,\n"
        ).encode())
        first, missing = view["items"]
        self.assertEqual(first["number"], "01")
        self.assertEqual(first["points"], 2.5)
        self.assertEqual(first["kind"], "选择题")
        self.assertIn("A. 六个\nB. 八个", first["question"])
        self.assertEqual((missing["points"], missing["page"]), (0.0, 1))
        self.assertEqual(missing["number"], "")
        self.assertTrue(any("待补齐" in warning for warning in view["warnings"]))

    def test_csv_rejects_ambiguous_or_malformed_records(self):
        for source in (
            "答案,题型\nB,选择题", "题干,question\n甲,乙", "question,分值\n甲,2,乙",
            '题干\n"未闭合', "题干,页码\n甲,-2", "题干,页码\n甲,101", "题干\n",
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                preview_paper("file.csv", source.encode())

    def test_section_scores_and_explicit_overrides(self):
        view = _text(
            "原创练习\n一、选择题（每小题 2 分，共 4 分）\n"
            "1. 计算机网络是什么？（2分）\n2. 第二题（2分）\n"
            "二、解答题（每题 6 分）\n第 3 题：（本题满分 5 分）说明计算过程。\n"
            "4、简述理由。\n章节：概率论\n考点：条件概率\n"
            "三、填空题（共 10 分）\n5．填入结果。"
        )
        rows = view["items"]
        self.assertEqual([r["number"] for r in rows], list("12345"))
        self.assertEqual([r["points"] for r in rows], [2, 2, 5, 6, 0])
        self.assertEqual(rows[0]["question"], "计算机网络是什么？")
        self.assertEqual(rows[3]["chapter"], "概率论")
        self.assertEqual(rows[3]["topic"], "条件概率")
        self.assertEqual(rows[-1]["kind"], "填空题")

    def test_continuations_and_subquestions(self):
        result = _text(
            "1. 填空题甲\n3.14 × 2 = ____\n（1）第一问\n（2）第二问\n第1页 共2页"
            "\f续写计算。\n2．题干乙\nA、选项甲\nB、选项乙"
        )
        first, second = result["items"]
        self.assertEqual(first["question"], "填空题甲\n3.14 × 2 = ____\n（1）第一问\n（2）第二问\n续写计算。")
        self.assertEqual(first["page"], 1)
        self.assertEqual(second["page"], 2)
        self.assertEqual(second["kind"], "选择题")

    def test_inline_answers_and_numbered_solution_steps(self):
        a, b = _text(
            "1. 甲问题？（4分） 答案：A 解析：如下\n1. 检查条件\n2. 代入\n"
            "2. 乙问题（2分）【答案】B【解析】由定义得到结论。"
        )["items"]
        self.assertEqual((a["question"], a["answer"]), ("甲问题？", "A"))
        self.assertEqual(a["explanation"], "如下\n1. 检查条件\n2. 代入")
        self.assertEqual((b["question"], b["answer"], b["explanation"]),
                         ("乙问题", "B", "由定义得到结论。"))

    def test_appendix_matches_only_unique_numbers(self):
        view = _text("1. 甲\n1. 乙\n2. 丙\n参考答案与解析\n1. A\n2. B\n解析：理由\n9. C")
        self.assertEqual([r["answer"] for r in view["items"]], ["", "", "B"])
        self.assertEqual(view["items"][-1]["explanation"], "理由")
        self.assertTrue(any("未自动关联" in w for w in view["warnings"]))
        self.assertTrue(any("重复" in w for w in view["warnings"]))

    def test_kind_before_score_and_answer_line_breaks(self):
        row = _text("1. 【计算题】（6 分）求 6 的平方。\n第1页（共1页）\n参考答案：\n36")["items"][0]
        self.assertEqual((row["kind"], row["points"]), ("计算题", 6.0))
        self.assertEqual((row["question"], row["answer"]), ("求 6 的平方。", "36"))

    def test_no_silent_truncation(self):
        source = "1. " + "甲" * 6100
        result = _text(source)
        self.assertEqual(result["items"][0]["question"], source[3:])
        self.assertTrue(any("保存限制" in w for w in result["warnings"]))

    def test_compact_answer_key(self):
        for title in ("参考答案", "参考答案：", "答案：", "答案及解析"):
            rows = _text(f"1. 甲\n2. 乙\n3. 丙\n{title}\n1.A 2.B 3、CD")["items"]
            self.assertEqual([r["answer"] for r in rows], ["A", "B", "CD"])

    def test_pdf_continued_options_and_source_page(self):
        data = _pdf(
            ["一、单项选择题（每小题 2 分）", "1. 每页 4 KiB 按字节编址，偏移占几位？",
             "A. 10    B. 11", "第 1 页 共 2 页"],
            ["C. 12    D. 13", "答案：C", "解析：一页有 4096 字节。", "2．求 8 除以 4 的商。"],
        )
        view = preview_paper("a.PDF", data)
        self.assertEqual(view["pages"], 2)
        first, second = view["items"]
        self.assertEqual((first["page"], second["page"]), (1, 2))
        self.assertEqual((first["points"], first["kind"]), (2.0, "单项选择题"))
        self.assertIn("C. 12", first["question"])
        self.assertNotIn("第 1 页", first["question"])
        self.assertNotIn("答案", first["question"])
        self.assertEqual(first["answer"], "C")
        self.assertEqual(first["explanation"], "一页有 4096 字节。")

    def test_missing_pdf_text_is_visible(self):
        with self.assertRaisesRegex(ValueError, "扫描件"):
            preview_paper("a.pdf", _pdf([]))
        mixed = preview_paper("a.pdf", _pdf([], ["1. 已识别"]))
        self.assertEqual(mixed["items"][0]["page"], 2)
        self.assertTrue(any("补录：1" in w for w in mixed["warnings"]))

    def test_pdf_guards(self):
        for file in (b"bad", b"%PDF-invalid", _pdf(["1. 甲"], password="qa"), _pdf(*([[]] * 101))):
            with self.subTest(size=len(file)), self.assertRaises(ValueError):
                preview_paper("a.pdf", file)

    def test_invalid_type_size_and_encoding(self):
        for name, data in (
            ("a.txt", b""), ("a.txt", b"\xff"), ("a.csv", b"\x00"), ("a.xls", b"1. A"),
            ("a.txt", b"x" * (MAX_BYTES + 1)), ("a.txt", b"1. " + b"x" * 500_001),
            ("a.txt", b"\f" * 100), ("a.txt", b"not numbered"),
            ("a.txt", b"1. " + b"x" * 20_001), ("a.txt", b"1. abc\n" * 201),
            ("a.csv", b"question\n" + b"abc\n" * 201),
        ):
            with self.subTest(name=name, length=len(data)), self.assertRaises(ValueError):
                preview_paper(name, data)


if __name__ == "__main__":
    unittest.main()
