"""计算机组成原理卷面重算，全部使用本地原创题。"""

from fractions import Fraction
import math
import re
import unittest
from unittest.mock import patch

from deeptutor.services.practice import exam_co


def _numeric(stem):
    return [int(v, 0) for v in re.findall(r"0x[\dA-F]+|[0-9]+", stem)]


def _picked(item):
    return item["question"].splitlines()["ABCD".index(item["answer"]) + 1][3:]


class ComputerOrganizationTest(unittest.TestCase):
    def test_format_and_seed(self):
        sheet = exam_co.build(2027)
        self.assertEqual(sheet, exam_co.build(2027))
        self.assertEqual([r["points"] for r in sheet], [2] * 11 + [11, 12])
        self.assertEqual(len({r["topic"] for r in sheet}), 13)
        prompts = [set() for _ in sheet]
        for seed in range(64):
            items = exam_co.build(seed)
            for index, item in enumerate(items):
                prompts[index].add(item["question"])
                self.assertTrue(item["explanation"].strip())
                self.assertEqual(set(item), {"kind", "points", "topic", "question", "answer", "explanation"})
                if index < 11:
                    self.assertEqual(item["kind"], "选择题")
                    self.assertRegex(item["answer"], "^[ABCD]$")
                    options = item["question"].splitlines()[1:]
                    self.assertEqual([v[:3] for v in options], ["A. ", "B. ", "C. ", "D. "])
                    self.assertEqual(len(set(v[3:] for v in options)), 4)
                else:
                    self.assertEqual(item["kind"], "综合题")
                    self.assertIn("评分参考", item["explanation"])
                    parts = re.findall(r"（(\d+) 分）", item["question"])
                    self.assertEqual(sum(map(int, parts)), item["points"])
        self.assertTrue(all(len(p) >= 5 for p in prompts))
        for invalid in (-1, None, "1", True):
            with self.assertRaises(ValueError):
                exam_co.build(invalid)

    def test_numerical_answers_read_from_sheet(self):
        for seed in range(80):
            items = exam_co.build(seed)
            values = [_numeric(item["question"].splitlines()[0]) for item in items[:11]]
            picked = [_picked(i) for i in items[:11]]
            freq, count, weight, slow, fast = values[0]
            self.assertEqual(int(picked[0]) * freq * 100, count * (weight * slow + (100 - weight) * fast))
            mag, width, shift, final = values[1]
            self.assertEqual((width, final), (8, 16))
            signed = int.from_bytes(bytes.fromhex(picked[1][2:]), "big", signed=True)
            self.assertEqual(signed, math.floor(-mag / (2 ** shift)))
            _, word = values[2]
            bits = f"{word:032b}"
            exponent = int(bits[1:9], 2) - 127
            significand = 1 + sum(Fraction(int(b), 2 ** j) for j, b in enumerate(bits[9:], 1))
            self.assertEqual(int(picked[2]), (-1) ** int(bits[0]) * significand * 2 ** exponent)
            unit, data, total, bus = values[3]
            self.assertEqual(int(picked[3]) * unit * data, total * bus)
            rows, period, pause = values[4]
            self.assertEqual(Fraction(picked[4][:-1]) * period * 10000, rows * pause)
            width, bits, two, one = values[5]
            self.assertEqual(two * (1 << bits) ** 2 + one * (1 << bits) + int(picked[5]), 1 << width)
            pc, size, scale, bits, raw = values[6]
            delta = (int(picked[6], 16) - pc - size) // scale
            self.assertTrue(-128 <= delta <= 127)
            self.assertEqual(delta % (1 << bits), raw)
            cycle, instructions, stalls, bubble = values[7]
            self.assertEqual(int(picked[7]), (5 + instructions - 1) * cycle + stalls * bubble)
            self.assertEqual(int(picked[8]), sum(math.ceil(math.log2(g + 1)) for g in values[8]))
            mhz, count, ticks = values[9]
            self.assertEqual(int(picked[9][:-1]) * mhz * 10000, count * ticks)
            freq, bus, payload, setup, *_ = values[10]
            self.assertEqual(int(picked[10]) * (setup * bus + 8 * payload), payload * freq * bus)

    def test_choice_feedback_and_negative_shift(self):
        for seed in range(48):
            items = exam_co.build(seed)[:11]
            for item in items:
                options = item["question"].splitlines()[1:]
                reasons = item["explanation"].splitlines()
                for key, opt, why in zip("ABCD", options, reasons, strict=True):
                    verdict = "正确" if item["answer"] == key else "错误"
                    self.assertTrue(why.startswith(f"{key}. {verdict}（{opt[3:]}）。"))
            # 通过卷面重算算术右移、逻辑右移、零扩展和负数向零截断。
            stem, *options = items[1]["question"].splitlines()
            number, _, shift, _ = _numeric(stem)
            signed = math.floor(-number / 2**shift)
            keywords = {
                signed % 65536: "符号扩展后数值不变",
                math.trunc(-number / 2**shift) % 65536: "向零截断",
                signed % 256: "高字节为全 0",
                (256 - number) // 2**shift: "逻辑右移",
            }
            for opt, why in zip(options, items[1]["explanation"].splitlines(), strict=True):
                self.assertIn(keywords[int(opt[3:], 16)], why)

    def test_load_instruction_recomputed_from_bits(self):
        for seed in range(80):
            row = exam_co.build(seed)[11]
            lines = row["question"].splitlines()
            inst, base, start, _ = _numeric(lines[1])
            bits = f"{inst:032b}"
            code, s, t = (int(bits[a:b], 2) for a, b in [(0, 6), (6, 11), (11, 16)])
            displacement = int.from_bytes(inst.to_bytes(4, "big")[2:], "big", signed=True)
            position = base + displacement - start
            self.assertIn(position, (0, 4, 8))
            value = int("".join(reversed(lines[2].split()[position:position + 4])), 16)
            self.assertEqual(_numeric(row["answer"]), [
                1, code, s, t, 2, abs(displacement), base + displacement, 3, t, value,
            ])
            self.assertIn(f"位移 {displacement}", row["answer"])

    def test_cache_by_address_and_last_access_time(self):
        for seed in range(80):
            row = exam_co.build(seed)[12]
            lines = row["question"].splitlines()
            width, size, block, latency, penalty = _numeric(lines[0])
            sets = size * 1024 // (block * 2)
            seq = _numeric(lines[2])
            timestamps = {}
            hits = ""
            for time, current in enumerate(seq):
                group = timestamps.setdefault(current % sets, {})
                if current in group:
                    hits += "中"
                else:
                    hits += "失"
                    if len(group) == 2:
                        del group[min(group, key=group.get)]
                group[current] = time
            self.assertIn(hits, row["answer"])
            _, tag, index, offset, _, count, _, average = _numeric(row["answer"])
            self.assertEqual((2 ** index, 2 ** offset), (sets, block))
            self.assertEqual(tag + index + offset, width)
            self.assertEqual(count, hits.count("中"))
            self.assertEqual(average * len(seq), latency * len(seq) + penalty * hits.count("失"))

    def test_refuse_unverified_answers(self):
        for item in exam_co.build(13):
            bad = "B" if item["answer"] == "A" else "A"
            self.assertFalse(exam_co.verify({**item, "answer": bad}))
            self.assertFalse(exam_co.verify({**item, "question": ""}))
            self.assertFalse(exam_co.verify({**item, "points": 0}))
        with patch.object(exam_co, "verify", return_value=False):
            with self.assertRaisesRegex(ValueError, "独立复核"):
                exam_co.build(13)


if __name__ == "__main__":
    unittest.main()
