"""仅用本地生成的网络选择题验证选项、理由和边界。"""

from random import Random
import re
import unittest

from deeptutor.services.practice import exam_net
from deeptutor.services.practice.exam_choice import build_choice


class NetworkFeedbackTest(unittest.TestCase):
    def test_shuffled_feedback_matches_packet_lengths(self):
        positions = [set() for _ in range(8)]
        for seed in range(64):
            items = exam_net.build(seed)[:8]
            for i, row in enumerate(items):
                _, *options = row["question"].splitlines()
                positions[i].add(row["answer"])
                self.assertEqual(len(set(x[3:] for x in options)), 4)
                explanations = row["explanation"].splitlines()
                for letter, opt, why in zip("ABCD", options, explanations, strict=True):
                    verdict = "正确" if letter == row["answer"] else "错误"
                    self.assertTrue(why.startswith(f"{letter}. {verdict}（{opt[3:]}）。"))
            stem, *options = items[0]["question"].splitlines()
            payload = int(re.search(r"交付 (\d+) 字节", stem)[1])
            keywords = {8: "外层 IPv4", 20: "缺少 UDP", 28: "正确", 40: "多计了 12"}
            for opt, why in zip(options, items[0]["explanation"].splitlines(), strict=True):
                self.assertIn(keywords[int(opt[3:]) - payload], why)
        self.assertTrue(all(s == set("ABCD") for s in positions))

    def test_routing_ties_have_one_key(self):
        ties = 0
        for seed in range(180):
            item = exam_net.build(seed)[4]
            stem, *options = item["question"].splitlines()
            numbers = [int(s) for s in re.findall(r"\d+", stem)]
            paths = [a+b for a, b in zip(numbers[:3], numbers[3:], strict=True)]
            if paths.count(min(paths)) > 1:
                ties += 1
                self.assertEqual(sum(int(x[3:]) == min(paths) for x in options), 1)
                self.assertEqual(item["explanation"].count(". 正确（"), 1)
        self.assertGreater(ties, 0)

    def test_choice_rejects_incomplete_or_multiline_explanations(self):
        args = (Random(0), "试题", "测试", 1, "解法")
        with self.assertRaises(ValueError):
            build_choice(*args, (1, "同值"), (2, "理由"), (3, "理由"))
        for bad in ("", "  ", "两\n行", "结尾换行\n"):
            with self.assertRaises(ValueError):
                build_choice(*args, (2, bad), (3, "理由"), (4, "理由"))
        row = build_choice(*args, (1, "同值"), (2, "原理由"), (2, "重复"), (3, "理由"), (4, "理由"))
        self.assertNotIn("重复", row["explanation"])
        self.assertNotIn("同值", row["explanation"])
        self.assertIn("原理由", row["explanation"])


if __name__ == "__main__":
    unittest.main()
