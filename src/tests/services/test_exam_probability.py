"""按公开题面核算原创概率统计部分，样例全部在内存中生成。"""

from fractions import Fraction as F
from io import BytesIO
from math import comb
import re
import unittest

from pypdf import PdfReader

from deeptutor.services.practice.exam_probability import build
from deeptutor.services.practice.paper_print import render_paper


LEVELS = ("basic", "standard", "challenge")


def picked(q):
    return F(q["question"].splitlines()["ABCD".index(q["answer"]) + 1][3:])


class ExamProbabilityTest(unittest.TestCase):
    def test_replay_choices_and_scope(self):
        for level in LEVELS:
            topics = set()
            for seed in range(64):
                rows = build(seed, "math1", level)
                self.assertEqual(rows, build(seed, "math1", level))
                self.assertEqual([q["points"] for q in rows], [5, 5, 5, 12])
                self.assertEqual([q["kind"] for q in rows], ["选择题", "选择题", "填空题", "解答题"])
                for q in rows[:2]:
                    options = q["question"].splitlines()[1:]
                    self.assertEqual([x[:3] for x in options], [ch+". " for ch in "ABCD"])
                    self.assertEqual(len(set(F(x[3:]) for x in options)), 4)
                    if q is rows[0]:
                        self.assertTrue(all(0 <= F(x[3:]) <= 1 for x in options))
                    notes = q["explanation"].splitlines()[1:]
                    self.assertEqual(len(notes), 4)
                    for option, note in zip(options, notes):
                        flag = "正确" if option[0] == q["answer"] else "错误"
                        label = f"{option[:3]}{flag}（{option[3:]}）。"
                        self.assertTrue(note.startswith(label), note)
                        self.assertGreater(len(note) - len(label), 5)
                self.assertGreaterEqual(picked(rows[0]), 0)
                self.assertLessEqual(picked(rows[0]), 1)
                self.assertIn("评分参考", rows[3]["explanation"])
                topics.add(rows[3]["topic"])
            self.assertEqual(len(topics), 2)
        for subject in ("math2", "408", ""):
            with self.assertRaises(ValueError):
                build(3, subject, "basic")

    def test_event_recomputed(self):
        for seed in range(48):
            for level in LEVELS:
                row = build(seed, "math1", level)[0]
                stem = row["question"].splitlines()[0]
                counts = [int(i) for i in re.findall(r"(\d+) 个", stem)]
                if "甲袋" in stem:
                    red, white, r, w, n, k = counts
                    prior = F(re.search(r"以概率 (\d+/\d+)", stem)[1])
                    a = prior * comb(red, k) * comb(white, n-k) / comb(red+white, n)
                    b = (1-prior) * comb(r, k) * comb(w, n-k) / comb(r+w, n)
                    expected = a / (a+b)
                else:
                    red, white, n = counts
                    if level == "challenge":
                        a = red * (comb(red+white-1, n-1) - comb(white, n-1))
                        b = white * (comb(red+white-1, n-1) - comb(white-1, n-1)
                                     - red*comb(white-1, n-2))
                        expected = F(a, a+b)
                    elif level == "standard":
                        expected = F(comb(red, 2) * white, comb(red+white, n) - comb(white, n))
                    else:
                        expected = F(2*red*white, (red+white)*(red+white-1))
                self.assertEqual(picked(row), expected)

    def test_moment_choices_from_joint_masses(self):
        for level in LEVELS:
            for seed in range(56):
                q = build(seed, "math1", level)[1]
                stem = q["question"].splitlines()[0]
                if "等可能" in stem:
                    n, cut = map(int, re.search(r"到 (\d+) 上.*不小于 (\d+)", stem).groups())
                    masses = [(F(1, n), x, int(x >= cut)) for x in range(1, n+1)]
                else:
                    a, b, c = map(F, re.findall(r"\d+/\d+", stem))
                    masses = [(pu*pv*pw, u+v, v+w)
                              for u, pu in enumerate((1-a, a))
                              for v, pv in enumerate((1-b, b))
                              for w, pw in enumerate((1-c, c))]
                ex = sum(p*x for p, x, _ in masses)
                ey = sum(p*y for p, _, y in masses)
                if level == "challenge":
                    k = int(re.search(r"X - (\d+)Y", stem)[1])
                    expected = sum(p*(x-k*y)**2 for p, x, y in masses)-(ex-k*ey)**2
                else:
                    expected = sum(p*x*y for p, x, y in masses)
                    if level == "standard":
                        expected -= ex*ey
                self.assertEqual(picked(q), expected)
                for line in q["explanation"].splitlines()[-4:]:
                    value = F(re.search(r"（([\d/]+)）", line)[1])
                    self.assertEqual("正确" in line, value == expected)

    def test_joint_density(self):
        for seed in range(0, 36, 2):
            for level in LEVELS:
                row = build(seed, "math1", level)[3]
                stem, answer = row["question"], row["answer"]
                term = re.search(r"为 c(.*?)，", stem)[1].strip()
                p = int(term[-1]) if "^" in term else int(term == "x")
                ratio = F(re.search(r"X < \(([\d/]+)\)", stem)[1])
                self.assertIn(f"c = {(p+1)*(p+2)}，", answer)
                self.assertIn(f"概率为 {ratio**(p+1)}。", answer)
                if level == "basic":
                    self.assertIn("E(Y) = 2/3。", answer)
                elif level == "standard":
                    self.assertIn(str(F(p+1, (p+3)**2*(p+4)))+"。", answer)
                else:
                    self.assertIn(str(F(p+2, (p+3)**2*(p+4)))+"。", answer)

    def test_estimation(self):
        for seed in range(1, 32, 2):
            for level in LEVELS:
                row = build(seed, "math1", level)[3]
                stem, answer = row["question"], row["answer"]
                n = int(re.search(r"容量为 (\d+)", stem)[1])
                k = 1 if level == "basic" else int(re.search(r"为 (\d+)x", stem)[1])
                r = n*k
                self.assertIn(f"(m/θ)^{r}，", answer)
                self.assertIn(str(F(1)+F(1, r)), answer)
                if level != "basic":
                    self.assertIn(f"θ²/{r*(r+2)}。", answer)
                if level == "challenge":
                    self.assertIn(f"θ²/{n*k*(k+2)}，", answer)

    def test_paper_and_solutions(self):
        for level in LEVELS:
            rows = [dict(q, number=str(i+1)) for i, q in enumerate(
                build(0, "math1", level) + build(7, "math1", level)
            )]
            sheet = dict(title="原创概率统计", year=2027, subject="math1", total=54, items=rows)
            for solutions in (False, True):
                pdf = PdfReader(BytesIO(render_paper(sheet, solutions=solutions)))
                text = "".join(p.extract_text() for p in pdf.pages)
                self.assertEqual(text.count("参考答案"), 8 if solutions else 0)
                self.assertNotIn("�", text)
