"""从线代试卷文字中复核答案和难度分支，不接触真实试题。"""

from fractions import Fraction as F
from io import BytesIO
import re
import unittest

from pypdf import PdfReader

from deeptutor.services.practice.exam_algebra import build
from deeptutor.services.practice.paper_print import render_paper


LEVELS = ("basic", "standard", "challenge")


def vectors(text):
    return [[F(x) for x in row.split(", ")] for row in re.findall(r"\(([-0-9/ ,]+)\)", text)]


def selection(item):
    return F(item["question"].splitlines()["ABCD".index(item["answer"]) + 1][3:])


class ExamAlgebraTest(unittest.TestCase):
    def test_structure_and_choices(self):
        for subject in ("math1", "math2"):
            for level in LEVELS:
                prompts = set()
                for seed in range(48):
                    out = build(seed, subject, level)
                    self.assertEqual(out, build(seed, subject, level))
                    self.assertEqual([v["points"] for v in out], [5, 5, 5, 12])
                    self.assertEqual([v["kind"] for v in out], ["选择题", "选择题", "填空题", "解答题"])
                    for q in out[:2]:
                        rows = q["question"].splitlines()[1:]
                        self.assertEqual([x[:3] for x in rows], [c + ". " for c in "ABCD"])
                        self.assertEqual(len({F(x[3:]) for x in rows}), 4)
                        notes = q["explanation"].splitlines()[1:]
                        self.assertEqual(len(notes), 4)
                        for option, note in zip(rows, notes):
                            flag = "正确" if option[0] == q["answer"] else "错误"
                            label = f"{option[:3]}{flag}（{option[3:]}）。"
                            self.assertTrue(note.startswith(label), note)
                            self.assertGreater(len(note) - len(label), 5)
                    self.assertIn("评分参考", out[-1]["explanation"])
                    prompts.add(out[-1]["topic"])
                self.assertEqual(len(prompts), 2)
        for args in ((1, "408", "standard"), (-1, "math1", "basic"), (0, "math1", "other")):
            with self.assertRaises(ValueError):
                build(*args)

    def test_determinant_and_rank_one(self):
        for seed in range(60):
            for level in LEVELS:
                item = build(seed, "math1", level)[0]
                stem = item["question"].splitlines()[0]
                rows = vectors(stem)
                if item["topic"] == "行列式性质":
                    u, v = rows[:2]
                    det = u[0]*v[1] - u[1]*v[0]
                    if level == "standard":
                        det *= -int(re.search(r"乘以 (\d+)", stem)[1])
                    elif level == "challenge":
                        det = (1+det)**3 / det
                    self.assertEqual(selection(item), det)
                else:
                    dot = sum(x*y for x, y in zip(*rows[:2]))
                    if level == "basic":
                        self.assertEqual(selection(item), 1+dot)
                    elif level == "standard":
                        self.assertEqual(selection(item)*(1+dot), 1)
                    else:
                        p = int(re.search(r"A = (\d+)I", stem)[1])
                        self.assertEqual(selection(item)*p*p*(p+dot), (2*p-1)**2*(2*(p+dot)-1))

    def test_extremes_from_symmetric_matrix_and_form(self):
        for level in LEVELS:
            for seed in range(52):
                q = build(seed, "math2", level)[1]
                stem = q["question"].splitlines()[0]
                if q["topic"] == "对称矩阵的谱":
                    rows = vectors(stem)
                    a, b, *_ = rows[0]
                    # 对二阶块先做矩阵多项式，再由迹和根间距求较大特征值。
                    if level == "basic":
                        expected = a + abs(b)
                    else:
                        k = int(re.search(r"A² - (\d+)A", stem)[1])
                        expected = a*a+b*b-k*a+abs(2*a*b-k*b)
                        if len(rows) == 3:
                            last = rows[2][2]
                            expected = max(expected, last**2-k*last)
                    self.assertEqual(selection(q), expected)
                else:
                    a = F(int(re.search(r"\+ (\d+)xy", stem)[1]), 2)
                    if level == "basic":
                        determinant = lambda t: t-a*a
                    else:
                        cross = re.search(r"(\d+)xz", stem)
                        b = F(int(cross[1]), 2) if cross else F()
                        c, d = map(int, re.search(r"(\d+)y² \+ (\d+)yz", stem).groups())
                        d = F(d, 2)
                        determinant = lambda t: c*t+2*a*b*d-b*b*c-a*a*t-d*d
                    answer = selection(q)
                    self.assertGreater(determinant(answer), 0)
                    self.assertLessEqual(determinant(answer-1), 0)

    def test_system_optimum_and_substitution(self):
        for seed in range(1, 48, 2):
            for level in LEVELS:
                q = build(seed, "math2", level)[3]
                t = int(re.search(r"t = (\d+)", q["answer"])[1])
                lines = q["question"].splitlines()
                nums = lambda i: [int(z) for z in re.findall(r"[0-9]+", lines[i])]
                a, b, d = nums(1)
                c, e = nums(2)
                p, n, g = nums(3)
                anchor, direction, basis, opt = vectors(q["answer"])
                self.assertEqual(direction, basis)
                for x, y, z in (anchor, opt, [s+r for s, r in zip(anchor, direction)]):
                    self.assertEqual((x+a*y+b*z, y+c*z, p*x+n*y+t*z), (d, e, g))
                if level != "basic":
                    weights = [1, 2, 3] if level == "challenge" else [1]*3
                    def score(r):
                        return sum(k*(x+r*y)**2 for k, x, y in zip(weights, opt, direction))
                    self.assertLess(score(0), score(1))
                    self.assertEqual(score(1), score(-1))

    def test_symmetric_transforms(self):
        for seed in range(0, 48, 2):
            for level in LEVELS:
                q = build(seed, "math1", level)[3]
                *matrix, w = vectors(q["question"].splitlines()[0])
                a, b, answer = vectors(q["answer"])
                self.assertEqual([x+y for x, y in zip(a, b)], w)
                self.assertEqual(sum(x*y for x, y in zip(a, b)), 0)
                def mv(x):
                    return [sum(y*z for y, z in zip(row, x)) for row in matrix]
                if level != "challenge":
                    expected = mv(mv(w))
                    self.assertEqual(answer, expected if level == "basic" else mv(mv(expected)))
                else:
                    k = int(re.search(r"A² \+ (\d+)I", q["question"])[1])
                    self.assertEqual([x+k*y for x, y in zip(mv(mv(answer)), answer)], w)

    def test_print_both_versions(self):
        for level in LEVELS:
            rows = [dict(q, number=str(i+1)) for i, q in enumerate(
                build(0, "math1", level) + build(7, "math1", level)
            )]
            paper = dict(title="原创线性代数", year=2027, subject="math1", total=54, items=rows)
            for solutions in (True, False):
                pdf = PdfReader(BytesIO(render_paper(paper, solutions=solutions)))
                text = "".join(page.extract_text() for page in pdf.pages)
                self.assertEqual(text.count("参考答案"), 8 if solutions else 0)
                self.assertNotIn("�", text)
