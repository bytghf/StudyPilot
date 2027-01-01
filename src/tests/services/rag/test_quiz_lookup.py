"""原创短文本验证题型、题号、续页和计算所需的证据边界。"""

import unittest

from deeptutor.services.rag.pipelines.llamaindex.quiz_lookup import (
    collect_questions,
    select_question,
)


class QuizLookupTests(unittest.TestCase):
    def resolve(self, query, pages, page=None):
        _, parts, reason = select_question(query, collect_questions(pages), page)
        return parts, reason

    def test_page_hint_and_kind_disambiguate_only_when_unique(self):
        pages = {1: "一、简答题\n1. 花期\n二、计算题\n1. 植株高度", 2: "三、计算题\n1. 叶片面积"}
        self.assertEqual(self.resolve("第1题", pages, 1), ({}, "quiz_ambiguous"))
        self.assertEqual(self.resolve("计算题第一题", pages), ({}, "quiz_ambiguous"))
        self.assertEqual(self.resolve("计算题第一题", pages, 2), ({2: "1. 叶片面积"}, None))
        self.assertEqual(self.resolve("简答题第1题", pages, 2), ({}, "quiz_page"))
        self.assertEqual(self.resolve("简答题第2题", pages), ({}, "quiz_missing"))

    def test_inline_boundary_repeated_header_and_empty_option(self):
        pages = {
            1: "二、单项选择题\n9．哪处可以观察到红枫？",
            2: "二、单项选择题\nA. 沙地 B. 冰面 C. 山麓 D. 湖底 10. 下一题",
        }
        parts, reason = self.resolve("请解释选择题第9题", pages)
        self.assertIsNone(reason)
        self.assertEqual(parts[2], "A. 沙地 B. 冰面 C. 山麓 D. 湖底")
        self.assertEqual(self.resolve("哪处可以观察到红枫？", pages)[0], parts)
        pages[2] = "A. 沙地 B. 冰面 C. 山麓 D. 10. 下一题"
        self.assertEqual(self.resolve("选择题第9题", pages), ({}, "quiz_options"))

    def test_subproblem_keeps_function_arguments_and_superscripts(self):
        pages = {1: "四、计算题\n1. 已知 f(1)=8，f(2)=12，求：\n（1）求和\n（2）求差的平方 x²。"}
        parts, reason = self.resolve("计算题第1题第（2）小问", pages)
        self.assertIsNone(reason)
        self.assertIn("f(1)=8，f(2)=12", parts[1])
        self.assertIn("x²", parts[1])
        self.assertNotIn("求和", parts[1])
        self.assertEqual(self.resolve("计算题第1题第3问", pages), ({}, "quiz_subpart"))

    def test_table_rows_are_not_footers_and_frame_belongs_to_faulted_page(self):
        stem = "四、计算题\n1. 页大小为1KB，页表如下，求1350和2570的物理地址。\n页号 页框号 存在位\n"
        query = "解释计算题第1题"
        clean = {1: stem + "1 7 1\n2 5 1"}
        self.assertIsNone(self.resolve(query, clean)[1])
        fault = {1: stem + "1 7 1\n2 5 0\n页号1调入后页框为4。"}
        self.assertEqual(self.resolve(query, fault), ({}, "page_fault"))
        fault[1] += "\n页号2调入后页框为6。"
        self.assertIsNone(self.resolve(query, fault)[1])

    def test_mapping_in_next_question_cannot_supply_the_missing_table(self):
        pages = {1: "四、计算题\n1. 页大小1KB，页表见下图。求1350的物理地址。\n2. 页号1对应页框号9。"}
        self.assertEqual(self.resolve("计算题第1题", pages), ({}, "page_table"))
        self.assertEqual(self.resolve("请根据页表计算1350的物理地址", pages), ({}, "page_table"))
        self.assertEqual(self.resolve("页表有哪些作用？", pages), ({}, None))
        self.assertEqual(self.resolve("这道题缺了哪些条件？", pages), ({}, "quiz_missing"))

    def test_gap_or_answer_section_cannot_fill_missing_choices(self):
        pages = {1: "选择题\n1. 选出合适的项目。", 3: "A. 甲 B. 乙 C. 丙 D. 丁"}
        self.assertEqual(self.resolve("选择题第1题", pages), ({}, "quiz_options"))
        pages = {1: "选择题\n1. 选出合适的项目。\n参考答案\nA. 甲 B. 乙 C. 丙 D. 丁"}
        self.assertEqual(self.resolve("选择题第1题", pages), ({}, "quiz_options"))

    def test_score_field_attached_to_the_heading_only(self):
        for prefix in ("", "得分\n", "得分　　", "得 分：___ "):
            with self.subTest(prefix=prefix):
                pages = {1: prefix + "一、选择题（每题2分）\n1、哪种方案得分最高？（ ）",
                         2: "A. 甲 B. 乙 C. 丙 D. 丁\n2、另一道题\nA. 星 B. 月 C. 日 D. 云"}
                self.assertEqual(len(collect_questions(pages)), 2)
                parts, reason = self.resolve("请解释选择题第1题", pages)
                self.assertIsNone(reason)
                self.assertEqual(list(parts), [1, 2])
                self.assertIn("得分最高", parts[1])
                self.assertNotIn("另一道题", parts[2])
                self.assertEqual(self.resolve("哪种方案得分最高？", pages)[0], parts)
                self.assertEqual(self.resolve("哪种方案得分最高？（ ）", pages)[0], parts)
        self.assertEqual(self.resolve("简答题第1题", {1: "简答题\n1、甲组\n得分依据是什么？"})[0],
                         {1: "1、甲组\n得分依据是什么？"})

    def test_numeric_continuation_and_real_duplicate_number(self):
        for separator in ("\n", "\n  ", " "):
            pages = {1: "二、计算题\n2、访问序列为 4、6、" + separator + "2、7、8。求缺页数。\n3、另一题"}
            parts, reason = self.resolve("计算题第2题", pages)
            self.assertIsNone(reason)
            self.assertEqual("".join(parts[1].split()), "2、访问序列为4、6、2、7、8。求缺页数。")
        repeated = {1: "得分 二、计算题\n2、访问序列为4、6。\n2、7、8分别出现几次？"}
        self.assertEqual(self.resolve("计算题第2题", repeated), ({}, "quiz_ambiguous"))

    def test_explaining_a_diagram_dependent_question_requires_the_diagram(self):
        pages = {1: "简答题\n1、结构如下图所示。指出故障节点。\n2、解释图的邻接矩阵。"}
        self.assertEqual(self.resolve("请解释简答题第1题", pages), ({}, "figure"))
        self.assertEqual(self.resolve("简答题第2题", pages)[1], None)
        self.assertIsNone(self.resolve("摘录简答题第1题题面", pages)[1])

    def test_linear_address_requires_the_same_table_but_concepts_do_not(self):
        for term in ("逻辑地址", "线性地址", "虚拟地址"):
            query = f"页大小为1KB，求{term}1350和2570对应的物理地址"
            self.assertEqual(self.resolve(query, {}), ({}, "page_table"))
        self.assertEqual(self.resolve("线性地址与物理地址有什么区别？", {}), ({}, None))
        self.assertEqual(self.resolve("每页大小为1KB，求线性地址1350的页内偏移", {}), ({}, None))
