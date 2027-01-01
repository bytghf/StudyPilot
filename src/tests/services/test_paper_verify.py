"""只用原创题和手算边界检查纸卷二次核算，不读试卷数据库。"""

import re
import unittest
from fractions import Fraction

from deeptutor.services.practice.diagnostic_lessons import LESSONS, make_question
from deeptutor.services.practice.paper_verify import verify_original


class PaperVerifyTest(unittest.TestCase):
    def test_generated_prompts_and_each_tampered_answer_component(self):
        for lesson, details in LESSONS.items():
            for skill in details["skills"]:
                stage = "variant" if skill == "apply" else "diagnostic"
                for seed in range(64):
                    item = make_question(lesson, skill, stage, seed)
                    stem, key = item["prompt"], item["answer"]
                    full = stem + "\n" + item["format"]
                    self.assertTrue(verify_original(lesson, skill, stem, key), stem)
                    self.assertTrue(verify_original(lesson, skill, full, key), full)
                    values = key.split("，")
                    for i, value in enumerate(values):
                        wrong = values.copy()
                        wrong[i] = str(Fraction(value) + 1)
                        self.assertFalse(verify_original(lesson, skill, full, "，".join(wrong)), stem)

    def test_no_answer_disclosure_or_guessing_when_input_is_unknown(self):
        item = make_question("paging", "offset", "diagnostic", 0)
        stem, answer = item["prompt"], item["answer"]
        for prompt in (
            stem + "答案为" + answer, stem + "\n", stem + "\n" + item["format"] + "附加条件",
            stem + stem, stem.replace("KiB", "KB"), stem.replace("4 KiB", "3 KiB"),
            "自行解释", "", None, "x" * 1025,
        ):
            self.assertFalse(verify_original("paging", "offset", prompt, answer))
        self.assertFalse(verify_original("arq", "offset", stem, answer))
        self.assertFalse(verify_original("paging", "apply", stem, answer))
        self.assertFalse(verify_original("other", "offset", stem, answer))
        for bad in ("", None, 12, True, "1/0", "12/0", "1.2e1", "12，", "12，0",
                    "6+6", "12\n#后缀", "0" * 200 + answer):
            self.assertFalse(verify_original("paging", "offset", stem, bad))

    def test_recomputes_changed_question_and_rejects_mapping_conflicts(self):
        item = make_question("paging", "offset", "diagnostic", 0)
        stem = item["prompt"].replace("4 KiB", "8 KiB")
        self.assertFalse(verify_original("paging", "offset", stem, item["answer"]))
        self.assertTrue(verify_original("paging", "offset", stem, "13"))

        item = make_question("paging", "apply", "variant", 12)
        stem, answer = item["prompt"], item["answer"]
        rows = re.findall(r"\([0-9]+, [0-9]+\) → [0-9]+", stem)
        self.assertEqual(len(rows), 4)
        original = "，".join(rows)
        self.assertTrue(verify_original(
            "paging", "apply", stem.replace(original, "，".join(reversed(rows))), answer,
        ))
        for changed in (
            rows[:-1], rows + [rows[0]], rows[:3] + [rows[1]],
            rows[:3] + [rows[0].split(" → ")[0] + " → 999"],
            rows[:3] + ["(1, 9999) → 99"],
        ):
            self.assertFalse(verify_original(
                "paging", "apply", stem.replace(original, "，".join(changed)), answer,
            ))

    def test_fractional_integral_and_primitive_consistency(self):
        stem = "函数 y = 3x⁵ 在区间 [−1, 2] 上连续。依次求该区间上的定积分和曲线与横轴之间的几何面积。"
        self.assertTrue(verify_original("integral", "apply", stem, "63/2，65/2"))
        self.assertTrue(verify_original("integral", "apply", stem, "31.5, 32.5"))
        self.assertFalse(verify_original("integral", "apply", stem, "65/2，63/2"))
        self.assertFalse(verify_original("integral", "apply", stem, "31.500000001, 32.5"))
        stem = "已知 F′(x) = 3x²，F(0) = 0。把 F(x) 写成 ax³，系数 a 是多少？"
        self.assertTrue(verify_original("integral", "primitive", stem, "1"))
        self.assertFalse(verify_original("integral", "primitive", stem.replace("ax³", "ax⁴"), "1"))

    def test_boundary_window_sizes(self):
        template = (
            "帧序号循环使用，全部编码可用，不另设轮次标记。发送窗口为 {} 帧。"
            "按题中顺序写出 GBN（接收窗口为 1）和SR（两端窗口相等） 所需的最少编号位数。"
        )
        for window, expected in ((7, "3，4"), (8, "4，4"), (9, "4，5"), (127, "7，8")):
            self.assertTrue(verify_original("arq", "apply", template.format(window), expected))
            self.assertFalse(verify_original(
                "arq", "apply", template.format(window).replace("接收窗口为 1", "接收窗口为 2"),
                expected,
            ))


if __name__ == "__main__":
    unittest.main()
