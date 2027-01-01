"""按最终题干独立核对操作系统部分，避免只测试内部参数。"""

from itertools import accumulate
import re
import unittest
from unittest.mock import patch

from deeptutor.services.practice import exam_os


def _values(line):
    return [int(n) for n in re.findall(r"\d+", line)]


def _expected(index, stem):
    fields = _values(stem)
    if index == 0:
        return sum(2 ** i for i in range(fields[0]))
    if index == 1:
        _, arrival, _, a, b, c = fields
        return a + (c if c < b else 0) - arrival
    if index == 2:
        initial, n, signal = fields
        return max(0, -(initial - n + signal))
    if index == 3:
        n, demand = fields
        return next(r for r in range(1, n * demand + 1) if (r + n - 1) // n >= demand)
    if index == 4:
        frames, *trace = fields
        loaded, faults = {}, 0
        for step, page in enumerate(trace):
            if page not in loaded:
                faults += 1
                if len(loaded) >= frames:
                    del loaded[min(loaded, key=loaded.get)]
            loaded[page] = step
        return faults
    if index == 5:
        tlb, rate, ram = fields
        return ((tlb + ram) * rate + (tlb + ram * 2) * (100 - rate)) / 100
    if index == 6:
        *holes, need = fields
        return next(h for h in sorted(holes) if h >= need) - need
    if index == 7:
        direct, size, width, count = fields
        per = size * 1024 // width
        tail = count - direct
        used = 1
        tail -= per
        if tail > 0:
            used += 1
        while tail > 0:
            tail -= per
            used += 1
        return used
    if index == 8:
        size, _, block = fields
        return block & (size * 8192 - 1)
    if index == 9:
        amount, limit = fields
        return len(range(0, amount, limit))
    raise AssertionError(index)


class ExamOsTest(unittest.TestCase):
    def test_layout(self):
        first = exam_os.build(19)
        self.assertEqual(first, exam_os.build(19))
        self.assertNotEqual(first, exam_os.build(20))
        self.assertEqual([row['points'] for row in first], [2] * 10 + [7, 8])
        self.assertEqual(len({row['topic'] for row in first}), 12)
        for i, row in enumerate(first):
            self.assertEqual(set(row), {'kind','points','topic','question','answer','explanation'})
            self.assertTrue(all(row.values()))
            self.assertEqual(row['kind'], '选择题' if i < 10 else '综合题')
            if i >= 10:
                self.assertIn('评分参考', row['explanation'])

    def test_generated_options_from_stem(self):
        labels = [set() for _ in range(10)]
        for seed in range(128):
            for i, row in enumerate(exam_os.build(seed)[:10]):
                stem, *options = row['question'].splitlines()
                self.assertEqual([v[:3] for v in options], ['A. ', 'B. ', 'C. ', 'D. '])
                values = [int(option[3:]) for option in options]
                self.assertEqual(len(set(values)), 4)
                self.assertIn(row['answer'], list('ABCD'))
                self.assertEqual(values['ABCD'.index(row['answer'])], _expected(i, stem))
                labels[i].add(row['answer'])
        self.assertTrue(all(len(s) == 4 for s in labels))

    def test_choice_feedback_and_wait_intervals(self):
        for seed in range(48):
            rows = exam_os.build(seed)[:10]
            for i, row in enumerate(rows):
                stem, *options = row["question"].splitlines()
                expected = _expected(i, stem)
                reasons = row["explanation"].splitlines()
                for key, option, why in zip("ABCD", options, reasons, strict=True):
                    verdict = "正确" if int(option[3:]) == expected else "错误"
                    self.assertTrue(why.startswith(f"{key}. {verdict}（{option[3:]}）。"))
            stem, *options = rows[1]["question"].splitlines()
            _, arrival, _, a, b, c = _values(stem)
            events = {
                a - arrival: "甲结束",
                a + c: "开始执行的时刻",
                a + c - arrival: "减去到达时刻",
                a + c + b - arrival: "周转时间",
            }
            for opt, why in zip(options, rows[1]["explanation"].splitlines(), strict=True):
                self.assertIn(events[int(opt[3:])], why)

    def test_disk_from_stem(self):
        for seed in range(128):
            row = exam_os.build(seed)[10]
            head, x, y, z, w, _, _, rpm, transfer = _values(row['question'].splitlines()[0])
            queue = [x, y, z, w]
            def movement(order):
                return sum(abs(v - u) for u, v in zip([head] + order, order))
            fcfs = movement(queue)
            pos, result = head, []
            while queue:
                choices = sorted((abs(pos - track), track) for track in queue)
                if len(choices) > 1:
                    self.assertNotEqual(choices[0][0], choices[1][0])
                pos = choices[0][1]
                queue.remove(pos)
                result.append(pos)
            sstf = movement(result)
            time = sstf / 10 + len(result) * (30000 / rpm + transfer)
            one, two, three = row['answer'].splitlines()
            self.assertEqual(_values(one), [1, fcfs])
            self.assertEqual(_values(two), [2, *result, sstf])
            self.assertEqual(three, f"（3）{time:.1f} ms。")

    def test_paging_from_stem(self):
        for seed in range(128):
            row = exam_os.build(seed)[11]
            text = row['question']
            size = int(re.search(r"页大小为 (\d+) KiB", text)[1]) * 1024
            virtual = int(re.search(r"0x[0-9A-F]{8}", text)[0], 16)
            offsets = [32 - ((size // 4).bit_length() - 1) - (size.bit_length() - 1),
                       (size // 4).bit_length() - 1, size.bit_length() - 1]
            bits = f"{virtual:032b}"
            cut = list(accumulate(offsets, initial=0))
            a,b,c = [int(bits[lo:hi],2) for lo,hi in zip(cut,cut[1:])]
            rows = re.findall(r"\((\d+), (\d+)\) 对应 (\d+)", text)
            frames = [int(f) for x,y,f in rows if (int(x),int(y)) == (a,b)]
            self.assertEqual(len(frames), 1)
            one,two,three = row['answer'].splitlines()
            self.assertEqual(_values(one), [1,*offsets])
            self.assertEqual(_values(two), [2,a,b,c])
            self.assertEqual(_values(three), [3,frames[0],frames[0]*size+c])

    def test_invalid_recheck_rejects_assembly(self):
        with patch.object(exam_os, '_check', side_effect=ValueError('独立验算未通过')):
            with self.assertRaises(ValueError):
                exam_os.build(1)
        with self.assertRaises(ValueError):
            exam_os._check(7, 8)
