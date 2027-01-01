"""脱离用户数据，按对外题干独立验算阶段 02 三个专题。"""

import json
import re
import unittest
from fractions import Fraction

from deeptutor.services.practice.diagnostic_lessons import (
    LESSONS,
    grade,
    make_question,
    recommend_lesson,
)


class DiagnosticLessonTest(unittest.TestCase):
    def test_method_cards_and_prerequisites(self):
        self.assertEqual(set(LESSONS), {"paging", "integral", "arq"})
        for lesson in LESSONS.values():
            skills = list(lesson["skills"])
            self.assertEqual(len(skills), 4)
            self.assertEqual(skills[-1], "apply")
            self.assertEqual(lesson["edges"], [(skill, "apply") for skill in skills[:-1]])
            self.assertEqual(set(skills), set(lesson["cards"]))
            for card in lesson["cards"].values():
                keys = ("title", "recognize", "condition", "reason", "pitfall", "example", "source")
                for key in keys:
                    self.assertTrue(card[key].strip())
                self.assertGreaterEqual(len(card["steps"]), 2)
                self.assertIn("原创", card["source"])

    def test_replay_and_grading_all_stages(self):
        for lesson, details in LESSONS.items():
            for skill in details["skills"]:
                for stage in ("diagnostic", "drill", "variant", "retest"):
                    prompts = set()
                    for seed in range(64):
                        case = (lesson, skill, stage, seed)
                        q = make_question(*case)
                        prompts.add(q["prompt"])
                        keys = ("prompt", "format", "hint", "explanation")
                        self.assertTrue(all(q[k] for k in keys))
                        self.assertEqual(json.loads(json.dumps(q)), make_question(*case), case)
                        self.assertTrue(grade(q, q["answer"]), case)
                        wrong = "，".join("123456789" for _ in q["answer"].split("，"))
                        self.assertFalse(grade(q, wrong), case)
                    self.assertGreaterEqual(len(prompts), 8, (lesson, skill, stage))

    def test_paging_basics(self):
        for stage in ("diagnostic", "drill"):
            for seed in range(64):
                q = make_question("paging", "offset", stage, seed)
                n, unit = re.search(r"页面大小为 (\d+) (KiB|B)", q["prompt"]).groups()
                size = int(n) * (1024 if unit == "KiB" else 1)
                self.assertEqual(1 << int(q["answer"]), size)

                q = make_question("paging", "index", stage, seed)
                p = q["prompt"]
                if stage == "diagnostic":
                    count = 1 << int(re.search(r"索引占 (\d+) 位", p)[1])
                else:
                    count = int(re.search(r"有 (\d+) 项", p)[1])
                page = int(re.search(r"虚页号为 (\d+)", p)[1])
                self.assertTrue(grade(q, "%d,%d" % divmod(page, count)), p)

                q = make_question("paging", "frame", stage, seed)
                size, frame, offset = map(int, re.findall(r"\d+", q["prompt"]))
                self.assertTrue(grade(q, str(frame * size + offset)), q["prompt"])

    def test_integral_basics(self):
        for stage in ("diagnostic", "drill"):
            for seed in range(64):
                q = make_question("integral", "primitive", stage, seed)
                coeff, degree = re.search(r"= (\d+)x([²³⁴⁵]?)，", q["prompt"]).groups()
                power = {"": 1, "²": 2, "³": 3, "⁴": 4, "⁵": 5}[degree]
                self.assertEqual(Fraction(q["answer"]) * (power + 1), int(coeff))

                q = make_question("integral", "sign", stage, seed)
                a, b, slope, *offset = map(int, re.findall(r"-?\d+", q["prompt"]))
                intercept = offset[0] if offset else 0
                # 零点为整数，各单位小段的中点可独立判断该段是否在横轴下方。
                length = sum(slope * (x + 0.5) + intercept < 0 for x in range(a, b))
                self.assertTrue(grade(q, str(length)), q["prompt"])

                q = make_question("integral", "area", stage, seed)
                area = sum(map(int, re.findall(r"\d+", q["prompt"])))
                self.assertTrue(grade(q, str(area)), q["prompt"])

    def test_arq_basics(self):
        for stage in ("diagnostic", "drill"):
            for seed in range(64):
                q = make_question("arq", "space", stage, seed)
                if stage == "diagnostic":
                    size = 1 << int(re.search(r"用 (\d+) 位", q["prompt"])[1])
                else:
                    size = int(re.search(r"到 (\d+)", q["prompt"])[1]) + 1
                self.assertTrue(grade(q, str(size)), q["prompt"])
                for skill in ("gbn", "sr"):
                    q = make_question("arq", skill, stage, seed)
                    if stage == "diagnostic":
                        count = 1 << int(re.search(r"编号占 (\d+) 位", q["prompt"])[1])
                    else:
                        count = int(re.search(r"共 (\d+) 个", q["prompt"])[1])
                    self.assertEqual(count, size)
                    sender = int(q["answer"])
                    receiver = sender if skill == "sr" else 1
                    self.assertEqual(sender + receiver, count)

    def test_physical_address_from_bit_fields(self):
        for stage in ("variant", "retest"):
            for seed in range(64):
                q = make_question("paging", "apply", stage, seed)
                p = q["prompt"]
                page_size = 1024 * int(re.search(r"页大小 (\d+) KiB", p)[1])
                width = int(re.search(r"(\d+) 位二级索引", p)[1])
                address = int(re.search(r"虚拟地址 (\w+) ", p)[1], 0)
                rows = re.findall(r"\((\d+), (\d+)\) → (\d+)", p)
                frames = {(int(d), int(i)): int(frame) for d, i, frame in rows}
                self.assertEqual(len(frames), 4)
                self.assertEqual(len(set(frames.values())), 4)
                shift = page_size.bit_length() - 1
                directory = address >> (width + shift)
                index = (address >> shift) & ((1 << width) - 1)
                physical = (frames[directory, index] << shift) | (address & (page_size - 1))
                self.assertTrue(grade(q, hex(physical)), p)

    def test_integral_and_area_by_quadrature(self):
        # 五点闭型 Newton-Cotes 对不超过五次的多项式精确，独立于出题端的原函数。
        def integrate(a, b, coeff, degree):
            step = Fraction(b - a, 4)
            weights = (7, 32, 12, 32, 7)
            samples = (coeff * (a + i * step) ** degree for i in range(5))
            return 2 * step * sum(w * y for w, y in zip(weights, samples)) / 45

        for stage in ("variant", "retest"):
            for seed in range(64):
                q = make_question("integral", "apply", stage, seed)
                p = q["prompt"]
                pattern = r"y = (-?\d+)x([³⁵]?) 在区间 \[−(\d+), (\d+)\]"
                coeff, power, a, b = re.search(pattern, p).groups()
                n = {"": 1, "³": 3, "⁵": 5}[power]
                left = integrate(-int(a), 0, int(coeff), n)
                right = integrate(0, int(b), int(coeff), n)
                self.assertTrue(grade(q, f"{left + right}, {abs(left) + abs(right)}"), p)

    def test_minimum_bits_by_enumeration(self):
        for stage in ("variant", "retest"):
            for seed in range(64):
                q = make_question("arq", "apply", stage, seed)
                p = q["prompt"]
                window = int(re.search(r"(\d+) 帧", p)[1])
                gbn = next(n for n in range(1, 11) if (1 << n) - 1 >= window)
                sr = next(n for n in range(1, 11) if (1 << n) // 2 >= window)
                self.assertTrue(grade(q, f"{gbn} {sr}"), p)

    def test_numeric_equivalence_and_invalid_inputs(self):
        pair = {"answer": "-3/2，1/2", "format": "依次填两个数。"}
        self.assertTrue(grade(pair, " −１．５，１ ／ ２ "))
        self.assertTrue(grade(pair, "-6/4 .5"))
        self.assertFalse(grade(pair, "1/2,-3/2"))
        self.assertFalse(grade(pair, "-1.5,0.49999999999999"))
        for malformed in ("", "1", "−1.5，1/0", "2³,0.5", "0xff,0.5", "1/2, .", "2" * 161):
            with self.assertRaisesRegex(ValueError, "[一-龥]"):
                grade(pair, malformed)
        single = make_question("paging", "frame", "retest", 0)
        self.assertTrue(grade(single, hex(int(single["answer"])).upper()))

    def test_suggestions_require_unambiguous_evidence(self):
        for text, expected in (
            ("二级页表如何算页内偏移？", "paging"),
            ("∫ x² dx", "integral"),
            (r"\int_0^1 x^2 dx", "integral"),
            ("虚页号如何拆成两级索引？", "paging"),
            ("序号空间为 32", "arq"),
            ("如何算曲线与横轴之间的面积？", "integral"),
            ("GBN和ＳＲ有何区别？", "arq"),
            ("如何求不定积分？", None),
            ("页表或滑动窗口", None),
            ("未指定专题", None),
        ):
            self.assertEqual(recommend_lesson(text), expected)

    def test_invalid_parameters(self):
        for args in (
            ("other", "apply", "drill", 1),
            ("paging", "sign", "diagnostic", 1),
            ("paging", "offset", "missing", 1),
            ("arq", "gbn", "drill", -1),
            ("integral", "sign", "drill", True),
        ):
            with self.assertRaises(ValueError):
                make_question(*args)
