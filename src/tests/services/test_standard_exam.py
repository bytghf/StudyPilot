"""四科组卷与网络题的独立抽检，素材均为原创。"""

from collections import Counter
from fractions import Fraction
import re
import unittest
from unittest.mock import patch

from deeptutor.services.practice import exam_net
from deeptutor.services.practice.paper_compose import standard_408


class StandardExamTest(unittest.TestCase):
    def test_network_values(self):
        for seed in range(64):
            rows = exam_net.build(seed)
            self.assertEqual([r["points"] for r in rows], [2] * 8 + [9])
            values = []
            for item in rows[:8]:
                stem, *options = item["question"].splitlines()
                self.assertEqual(len(set(opt[3:] for opt in options)), 4)
                answer = int(options["ABCD".index(item["answer"])][3:])
                values.append((list(map(int, re.findall(r"[0-9]+", stem))), answer))
            (n, _, _), actual = values[0]
            self.assertEqual(actual, 20 + 8 + n)
            (levels, baud), actual = values[1]
            self.assertEqual(levels, 2 ** (actual // baud))
            (width,), actual = values[2]
            self.assertEqual(2 * actual, 1 << width)
            (_, _, _, addr, prefix), actual = values[3]
            self.assertEqual(actual, addr | (255 >> (prefix - 24)))
            delays, actual = values[4]
            self.assertEqual(actual, min(a+b for a,b in zip(delays[:3],delays[3:])))
            fields, actual = values[5]
            self.assertEqual(actual, sum(fields))
            fields, actual = values[6]
            self.assertEqual(8 * actual, fields[-2] - 20)
            (objects,), actual = values[7]
            self.assertEqual(actual, objects+2)
            q = rows[8]
            delay = int(re.search(r"传播时延为 (\d+)", q["question"]).group(1))
            w = int(re.search(r"均为 (\d+) 帧", q["question"]).group(1))
            period = 2*delay+1
            self.assertIn(f"{period} ms",q["answer"])
            self.assertIn(str(Fraction(w,period)),q["answer"])

    def test_four_subject_layout(self):
        for seed in range(20):
            layout = standard_408(2027, seed)
            self.assertTrue(layout["complete"])
            items = layout["draft"]["items"]
            self.assertEqual([q["number"] for q in items], [str(i) for i in range(1,48)])
            self.assertEqual([q["points"] for q in items], [2]*40+[10,13,11,12,7,8,9])
            self.assertEqual([q["kind"] for q in items], ["选择题"]*40+["综合题"]*7)
            points = Counter()
            for item in items:
                points[item["chapter"]] += item["points"]
            self.assertEqual(points, {"数据结构":45, "计算机组成原理":45,"操作系统":35,"计算机网络":25})
            self.assertEqual(len({q["question"] for q in items}),47)
            self.assertTrue(all(q["answer"] in list("ABCD") for q in items[:40]))

    def test_unverified_section_blocks_completion(self):
        with patch.object(exam_net,"build",side_effect=ValueError("校验失败")) as build:
            result=standard_408(2027, 1)
            self.assertFalse(result["complete"])
            self.assertEqual(result["verified"],38)
            self.assertEqual(build.call_count,3)


if __name__ == "__main__":
    unittest.main()
