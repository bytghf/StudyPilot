"""从题面独立提取条件，核对 408 数据结构题的选项、数值和分值。"""

from bisect import bisect_left, insort
from collections import Counter
import heapq
from math import ceil, inf
import re
import unittest
from unittest.mock import patch

from deeptutor.services.practice import exam_ds


def _numbers(text):
    return list(map(int, re.findall(r"\d+", text)))


def _postfix(expr):
    tokens = expr.split()

    def read():
        x = tokens.pop()
        if x.isnumeric():
            return int(x)
        right, left = read(), read()
        if x == "*":
            return left * right
        return left + right if x == "+" else left - right

    return read()


def _merge_cost(weights):
    heapq.heapify(weights)
    result = 0
    while len(weights) > 1:
        total = heapq.heappop(weights) + heapq.heappop(weights)
        result += total
        heapq.heappush(weights, total)
    return result


def _path(text):
    nodes = "ABCDE"
    distances = {(a, b): (0 if a == b else inf) for a in nodes for b in nodes}
    for a, b, cost in re.findall(r"([A-E]) 到 ([A-E]) 为 (\d+)", text):
        distances[a, b] = int(cost)
    for k in nodes:
        for i in nodes:
            for j in nodes:
                distances[i, j] = min(distances[i, j], distances[i, k] + distances[k, j])
    return distances["A", "E"]


def _results(stems):
    n, pos, _ = _numbers(stems[0])
    yield len(range(pos, n + 1))
    yield _postfix(stems[1].split("“")[1].split("”")[0])
    _, maximum, head, tail, removed, added = _numbers(stems[2])
    yield (tail + added - head - removed) % (maximum + 1)
    _, index, steps = _numbers(stems[3])
    yield index >> steps
    yield _merge_cost(_numbers(stems[4]))
    yield _path(stems[5])
    yield sum(sum(range(1, size - 1)) for size in _numbers(stems[6]))
    frequencies = sorted(_numbers(stems[7]), reverse=True)
    yield sum(sum(frequencies[i:]) for i in range(len(frequencies)))
    *keys, target = _numbers(stems[8])
    depth = 1
    while keys:
        mid = (len(keys) - 1) // 2
        if keys[mid] == target:
            break
        keys = keys[:mid] if target < keys[mid] else keys[mid+1:]
        depth += 1
    yield depth
    n, passes = _numbers(stems[9])
    yield ceil(n / (1 << passes))
    ordered = []
    swaps = 0
    for value in _numbers(stems[10]):
        swaps += len(ordered) - bisect_left(ordered, value)
        insort(ordered, value)
    yield swaps


class ExamDSTest(unittest.TestCase):
    def test_shape_and_repeatability(self):
        first = exam_ds.build(914)
        self.assertEqual(first, exam_ds.build(914))
        self.assertNotEqual(first, exam_ds.build(915))
        self.assertEqual([q["points"] for q in first], [2] * 11 + [10, 13])
        self.assertEqual([q["kind"] for q in first], ["选择题"] * 11 + ["综合题"] * 2)
        self.assertEqual({q["topic"] for q in first}, {"线性表", "栈和队列", "树", "图", "查找", "排序"})
        self.assertEqual([q["topic"] for q in first[-2:]], ["查找", "线性表"])
        for item in first:
            self.assertEqual(set(item), {"kind", "points", "topic", "question", "answer", "explanation"})
            self.assertTrue(item["explanation"].strip())
        for item in first[-2:]:
            self.assertEqual(sum(map(int, re.findall(r"（(\d+) 分）", item["question"]))), item["points"])
            for part in ("（1）", "（2）", "（3）"):
                self.assertIn(part, item["explanation"])
                self.assertIn(part, item["answer"])

    def test_choice_values_from_visible_payload(self):
        letters = [set() for _ in range(11)]
        for seed in range(128):
            questions = exam_ds.build(seed)[:11]
            stems = [q["question"].splitlines()[0] for q in questions]
            for index, (item, answer) in enumerate(zip(questions, _results(stems), strict=True)):
                with self.subTest(seed=seed, index=index):
                    options = dict(re.findall(r"^([A-D])\. (\d+)$", item["question"], re.M))
                    self.assertEqual(set(options), set("ABCD"))
                    self.assertEqual(len(set(options.values())), 4)
                    self.assertEqual(int(options[item["answer"]]), answer)
                    letters[index].add(item["answer"])
        for used in letters:
            self.assertEqual(used, set("ABCD"))

    def test_choice_reasons_and_equal_values(self):
        # 230 号种子的哈夫曼树恰好有两倍于总权值的带权路径长度。
        for seed in [*range(48), 230]:
            sheet = exam_ds.build(seed)[:11]
            stems = [row["question"].splitlines()[0] for row in sheet]
            for row, target in zip(sheet, _results(stems), strict=True):
                options = row["question"].splitlines()[1:]
                reasons = row["explanation"].splitlines()
                for letter, option, why in zip("ABCD", options, reasons, strict=True):
                    verdict = "正确" if int(option[3:]) == target else "错误"
                    self.assertTrue(why.startswith(f"{letter}. {verdict}（{option[3:]}）。"))
            # 不能只凭最小选项猜出最短距离。
            distances = [int(opt[3:]) for opt in sheet[5]["question"].splitlines()[1:]]
            self.assertLess(min(distances), _path(stems[5]))
            node, levels = _numbers(stems[3])[-2:]
            for option, why in zip(sheet[3]["question"].splitlines()[1:], sheet[3]["explanation"].splitlines(), strict=True):
                if int(option[3:]) == node >> (levels - 1):
                    self.assertIn(f"上移 {levels - 1} 层", why)
                if int(option[3:]) == node >> (levels + 1):
                    self.assertIn(f"上移 {levels + 1} 层", why)

    def test_block_search_from_visible_payload(self):
        for seed in range(128):
            item = exam_ds.build(seed)[11]
            groups = [_numbers(text) for text in re.findall(r"块为 ([\d、]+)", item["question"])]
            uppers = [max(group) for group in groups]
            hit, miss = map(int, re.findall(r"查找 (\d+)", item["question"]))
            i = bisect_left(uppers, hit)
            j = bisect_left(uppers, miss)
            self.assertNotIn(miss, groups[j])
            total = sum(
                block + offset
                for block, group in enumerate(groups, 1)
                for offset, _ in enumerate(group, 1)
            )
            answers = item["answer"].splitlines()
            self.assertEqual(_numbers(answers[0]), [1, *uppers, i + groups[i].index(hit) + 2])
            self.assertEqual(_numbers(answers[1]), [2, j + 1, j + 1 + len(groups[j])])
            self.assertEqual(_numbers(answers[2]), [3, total])

    def test_stable_compaction_from_visible_payload(self):
        for seed in range(128):
            item = exam_ds.build(seed)[12]
            *data, limit = _numbers(item["question"].splitlines()[0])
            seen = Counter()
            kept = []
            moves = 0
            for index, x in enumerate(data):
                seen[x] += 1
                if seen[x] <= limit:
                    moves += int(index > len(kept))
                    kept.append(x)
            first, _, last = item["answer"].splitlines()
            self.assertEqual(_numbers(first), [1, *kept, len(kept)])
            self.assertEqual(_numbers(last), [3, moves])

    def test_mismatch_stops_generation(self):
        with patch.object(exam_ds, "_optimal_cost", return_value=-1):
            with self.assertRaisesRegex(ValueError, "验算"):
                exam_ds.build(5)


if __name__ == "__main__":
    unittest.main()
