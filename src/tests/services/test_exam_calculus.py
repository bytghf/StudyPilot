"""从可见题面和答案复算，不使用私人试卷或用户设置。"""

from fractions import Fraction as Q
from math import cos, exp, factorial, lgamma, pi, sin
import re
import unittest
from unittest.mock import patch

from deeptutor.services.practice import exam_calculus as calc


LEVELS = ("basic", "standard", "challenge")
SUBJECTS = ("math1", "math2")


def _selected(question):
    choices = dict(re.findall(r"^([A-D])\. (.+)$", question["question"], re.M))
    return choices[question["answer"]]


def _integers(text):
    return list(map(int, re.findall(r"[0-9]+", text)))


def _rows(subject, level, size=10):
    for seed in range(size):
        yield calc.build(seed, subject, level)


class ExamCalculusTest(unittest.TestCase):
    def test_contract_counts_scores_and_scope(self):
        exclusive = {"三重积分", "曲线积分", "空间解析几何", "幂级数"}
        for subject in SUBJECTS:
            nc, nf, nw, score = (6, 4, 4, 96) if subject == "math1" else (8, 5, 5, 123)
            for level in LEVELS:
                for items in _rows(subject, level):
                    self.assertEqual([r["kind"] for r in items],
                                     ["选择题"]*nc + ["填空题"]*nf + ["解答题"]*nw)
                    self.assertEqual([r["points"] for r in items],
                                     [5]*(nc+nf) + [10] + [12]*(nw-1))
                    self.assertEqual(sum(q["points"] for q in items), score)
                    self.assertEqual({q["topic"] for q in items} & exclusive,
                                     exclusive if subject == "math1" else set())
                    for row in items:
                        self.assertEqual(set(row), {"kind", "points", "topic", "question",
                                                   "answer", "explanation"})
                        self.assertTrue(all(row.values()))
                        if row["kind"] == "选择题":
                            self.assertRegex(row["answer"], "^[A-D]$")
                            lines = row["question"].splitlines()
                            self.assertEqual(len(lines), 5)
                            self.assertEqual([s[:3] for s in lines[1:]], ["A. ", "B. ", "C. ", "D. "])
                            self.assertEqual(len({s[3:] for s in lines[1:]}), 4)
                            if row["topic"] != "幂级数":
                                self.assertEqual(len({Q(s[3:]) for s in lines[1:]}), 4)
                            notes = row["explanation"].splitlines()[1:]
                            self.assertEqual(len(notes), 4)
                            for option, note in zip(lines[1:], notes):
                                flag = "正确" if option[0] == row["answer"] else "错误"
                                label = f"{option[:3]}{flag}（{option[3:]}）。"
                                self.assertTrue(note.startswith(label), note)
                                self.assertGreater(len(note) - len(label), 5)
                        if row["kind"] == "填空题":
                            self.assertIn("______", row["question"])
                        if row["kind"] == "解答题":
                            scores = re.findall(r"（(\d+) 分）", row["explanation"])
                            self.assertEqual(sum(map(int, scores)), row["points"])
                            self.assertGreaterEqual(len(scores), 3)

    def test_difficulty_changes_tasks_not_only_numbers(self):
        for subject in SUBJECTS:
            rows = [calc.build(315, subject, level) for level in LEVELS]
            self.assertEqual(rows[1], calc.build(315, subject, "standard"))
            self.assertNotEqual(rows[1], calc.build(316, subject, "standard"))
            for signal, work in zip(("单调性", "最小常数", "bₙ"), rows):
                question = next(i for i in work if i["topic"] == "积分与不等式")
                self.assertIn(signal, question["question"])
            for signal, work in zip(("绕 x 轴", "积分两种次序", "原点赋值"), rows):
                region = next(i for i in work if i["topic"] == "平面区域与积分")
                self.assertIn(signal, region["question"])
        with self.assertRaises(ValueError):
            calc.build(0, "408", "basic")
        with self.assertRaises(ValueError):
            calc.build(0, "math2", "unknown")

    def test_choice_values_from_visible_conditions(self):
        # 逐一验证切线、换元后根数及二阶混合偏导。另有反函数、幂级数等专项复算。
        for level in LEVELS:
            for rows in _rows("math2", level, 28):
                mixed, roots, tangent = rows[3], rows[4], rows[7]
                stem = mixed["question"].splitlines()[0]
                if level == "basic":
                    value = int(re.search(r"= (\d+)xy", stem)[1])
                else:
                    a, b, c = re.search(r"u = (\d+)x \+ (\d+)y \+ (\d*)xy", stem).groups()
                    a, b, c = int(a), int(b), int(c or 1)
                    # 展开到二次项，读取 xy 系数。
                    value = c + (-a*b if "ln(" in stem else a*b)
                    if level == "challenge":
                        value += b-a
                self.assertEqual(Q(_selected(mixed)), value)
                stem = roots["question"].splitlines()[0]
                coef, height = map(int, re.search(r"− (\d+)t。.*= (-?\d+) 有", stem).groups())
                # 先用三次多项式判别式数全体实根，再以常数项的符号区分正、负根。
                disc = 4*coef**3-27*height**2
                count = 3 if disc > 0 else 2 if not disc else 1
                if level != "basic":
                    count = 1 if height > 0 else count-1
                if level == "challenge":
                    count *= 2
                self.assertEqual(int(_selected(roots)), count)
                a, b = re.search(r"x([²³⁴⁵]) exp\((\d+)\(x", tangent["question"]).groups()
                a, b = "²³⁴⁵".index(a)+2, int(b)
                target = (1-Q(1, a+b), 1+Q(1, a+b), Q(a*(a-1)+2*a*b+b*b, 2))[LEVELS.index(level)]
                self.assertEqual(Q(_selected(tangent)), target)

    def test_inverse_derivatives_direct_series_reversion(self):
        for level in LEVELS:
            for items in _rows("math1", level, 36):
                row = items[1]
                source = row["question"].splitlines()[0]
                match = re.search(r"x = (\d+)t \+ (\d+)t² \+ (\d*)t³ 和 y = t(?: \+ (\d+)t²)?", source)
                a, b, c, d = (int(match[1]), int(match[2]), int(match[3] or 1), int(match[4] or 0))
                # 将 t 写成 x 的幂级数，迭代直至三次项固定，再代入 y。
                first = second = third = Q(0)
                for _ in range(4):
                    first, second, third = (
                        Q(1, a), -b*first**2/a, -(2*b*first*second+c*first**3)/a
                    )
                coeff = (first, second + d*first**2, third + 2*d*first*second)
                i = LEVELS.index(level)
                self.assertEqual(Q(_selected(row)), coeff[i]*factorial(i+1))

    def test_math1_endpoint_and_vector(self):
        for level in LEVELS:
            for items in _rows("math1", level, 32):
                series, vector = items[4:6]
                source = series["question"].splitlines()[0]
                c, r = _integers(source.split("，")[0])
                left, right = ("[", "]") if level == "basic" else (
                    ("[", ")") if "(x − " in source else ("(", "]")
                )
                self.assertEqual(_selected(series), f"{left}{c-r}, {c+r}{right}")
                if level == "challenge":
                    match = re.search(r"z = (\d+)x² \+ (\d*)y 和平面 x \+ (\d+)y", vector["question"])
                    a, b, c = int(match[1]), int(match[2] or 1), int(match[3])
                    self.assertEqual(int(_selected(vector)), b - 2*a*c)

    def test_math2_improper_integral_and_trig(self):
        superscript = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
        for level in LEVELS:
            for items in _rows("math2", level, 14):
                improper, trig = items[5:7]
                text = improper["question"].splitlines()[0].translate(superscript)
                match = re.search(r"\(1 \+ x(\d+)\)(\d*)", text)
                high = int(match[1]) * int(match[2] or 1)
                ok = [p for p in range(-5, 21) if p + int("ln" in text) > -1 and high - p > 1]
                self.assertEqual(len(ok), int(_selected(improper)))
                text = trig["question"].splitlines()[0].translate(superscript)
                m, n = re.search(r"sin(\d+) x · cos(\d*) x", text).groups()
                m, n = int(m), int(n or 1)
                # 用降幂递推，避免直接套用生成器的阶乘公式。
                value = Q(1)
                while n > 1:
                    value *= Q(n - 1, n + m)
                    n -= 2
                value /= m + 1
                self.assertEqual(Q(_selected(trig)), value)

    def test_geometry_by_reversing_integration_order(self):
        for subject in SUBJECTS:
            for level in LEVELS:
                for rows in _rows(subject, level):
                    row = rows[11 if subject == "math1" else 14]
                    stem = row["question"]
                    a = int(re.match(r"区域 D 由抛物线 y = x² 与直线 y = ([234])x 围成。", stem)[1])
                    answer = row["answer"]
                    if level == "basic":
                        v = Q(re.search(r"体积为 \(([^)]+)\)π", answer)[1])
                        # 水平薄壳积分。
                        self.assertEqual(v, 2*(Q(2*a**5, 5) - Q(a**5, 3)))
                        self.assertIn(f"面积为 {Q(a**3, 6)}", answer)
                    elif level == "standard":
                        k = int(re.search(r"∬_D \((\d*)x", stem)[1] or 1)
                        val = Q(re.search(r"积分值为 ([^。]+)", answer)[1])
                        xmoment = (Q(a**4, 2) - Q(a**4, 3))/2
                        ymoment = Q(2*a**5, 5) - Q(a**5, 3)
                        self.assertEqual(val, k*xmoment + ymoment)
                    else:
                        k = int(re.search(r"cos\((\d*)π", stem)[1] or 1)
                        val = Q(re.search(r"积分值为 \(([^)]+)\)/π²", answer)[1])
                        # 令 u = y/(ax)，先沿 0 ≤ x ≤ au 积分，再对 u 求余弦矩。
                        self.assertAlmostEqual(float(val)/pi**2, a**3*(-1)**k/(k*pi)**2)

    def test_first_order_from_visible_data(self):
        # 从题面重建 y'，用四阶 Runge-Kutta 独立推进并累计面积。
        for subject in SUBJECTS:
            for level in LEVELS:
                seen = set()
                for items in _rows(subject, level, 18):
                    row = next(q for q in items if q["topic"] == "常微分方程")
                    stem, ans = row["question"], row["answer"]
                    if "y″" in stem:
                        seen.add("有界" if "有界" in stem else "重根")
                        continue
                    seen.add("一阶")
                    if level == "basic":
                        a, c, b = map(int, re.search(r"y′ \+ (\d+)y = (\d+)，y\(0\) = (\d+)", stem).groups())
                    else:
                        coeff, b, c = map(int, re.search(
                            r"\+ (\d+)∫₀ˣ y\(t\) dt = (\d+) \+ (\d+)x", stem).groups())
                        a = coeff + 1
                    slope = int(re.search(r"\+ (\d+)x²", stem)[1])*2 if level == "challenge" else 0
                    d, linear, q, power = re.search(
                        r"y = (\d+)(\(1 \+ x\))? \+ (\d+)/\(1 \+ x\)([³⁴⁵])", ans).groups()
                    d, q, power = int(d), int(q), "³⁴⁵".index(power)+3

                    def rhs(x, y):
                        return (c + slope*x - a*y)/(1+x)

                    def reported(x):
                        return d*(1+x if linear else 1) + q/(1+x)**power

                    end = int(re.search(r"、x = (\d+) 围成", stem)[1]) if level == "standard" else 3
                    y, area, h = b, 0, end/800
                    self.assertEqual(reported(0), b)
                    for i in range(800):
                        x = i*h
                        k1 = h*rhs(x, y)
                        k2 = h*rhs(x+h/2, y+k1/2)
                        k3 = h*rhs(x+h/2, y+k2/2)
                        k4 = h*rhs(x+h, y+k3)
                        area += h*(y + (k1+k2+k3)/6 - c/a)
                        y += (k1+2*k2+2*k3+k4)/6
                        if i % 100 == 99:
                            self.assertAlmostEqual(reported(x+h), y, places=7)
                    if level == "basic":
                        self.assertLess(rhs(0, b), 0)
                        self.assertIn(f"严格递减，极限为 {Q(c,a)}。", ans)
                    elif level == "standard":
                        self.assertIn(f"水平渐近线为 y = {Q(c,a)}", ans)
                        self.assertAlmostEqual(area, float(Q(re.search(r"面积为 ([^。]+)", ans)[1])), places=7)
                    else:
                        base, n, factor = re.search(r"r = \(([^)]+)\)\^\(1/(\d+)\)，M = \(([^)]+)\)r", ans).groups()
                        r = float(Q(base))**(1/int(n))
                        self.assertGreater(r, 1)
                        self.assertAlmostEqual(rhs(r-1, reported(r-1)), 0)
                        self.assertAlmostEqual(float(Q(factor))*r, reported(r-1))
                        self.assertLess(reported(r-1), b)
                        self.assertIn(f"m = M 或 m ≥ {b} 时有 1 个正根", ans)
                        self.assertIn(f"M < m < {b} 时有 2 个正根", ans)
                self.assertEqual(seen, {"一阶", "有界", "重根"})

    def test_open_path_direct_line_integral(self):
        for level in LEVELS:
            seen = set()
            for items in _rows("math1", level, 20):
                row = items[-1]
                stem, ans = row["question"], row["answer"]
                if "圆心" in stem:
                    seen.add("圆周")
                    continue
                seen.add("开曲线")
                if level != "challenge":
                    a, b, c = map(int, re.search(r"P = (\d+)x \+ λy，Q = (\d+)x \+ (\d+)y²", stem).groups())
                    self.assertIn(f"λ = {b}，φ(x,y) = ({a}/2)x² + {b}xy + ({c}/3)y³", ans)
                    lam = b if level == "basic" else int(re.search(r"改取 λ = (\d+)", stem)[1])
                    r, end = map(int, re.search(r"到 \((\d+),(\d+)\)", stem).groups())
                    # 路径无关时沿折线先走 y 再走 x，另一路径直接沿抛物线积分。
                    if level == "basic":
                        integral = Q(c*end**3, 3) + Q(a*r*r, 2) + lam*end*r
                    else:
                        self.assertEqual(end, r*r)
                        integral = Q(a*r*r, 2) + Q((lam+2*b)*r**3, 3) + Q(c*r**6, 3)
                    self.assertEqual(Q(re.search(r"积分值为 ([^。]+)", ans)[1]), integral)
                else:
                    a, b, h, b2, c, h2 = map(int, re.search(
                        r"P = (\d+)x \+ (\d+)y − (\d+)y/.*Q = (\d+)x \+ (\d+)y² \+ (\d+)x/", stem).groups())
                    self.assertEqual((b, h), (b2, h2))
                    r, k = map(int, re.search(r"ρ = (\d+) \+ 2t/π，t 由 0 增至 (\d+)π/2", stem).groups())
                    val, ang = re.search(r"积分为 ([^ ]+) \+ \(([^)]+)\)π", ans).groups()
                    self.assertIn("积分与路径有关", ans)
                    # 用折线逼近直接累加 PΔx + QΔy：不求参数导数，不取主辐角。
                    def polygon(n):
                        x0, y0, total = r, 0, 0
                        for i in range(1, n+1):
                            t = k*pi*i/(2*n)
                            x1, y1 = (r+k*i/n)*cos(t), (r+k*i/n)*sin(t)
                            x, y = (x0+x1)/2, (y0+y1)/2
                            total += (a*x+b*y-h*y/(x*x+y*y))*(x1-x0)
                            total += (b*x+c*y*y+h*x/(x*x+y*y))*(y1-y0)
                            x0, y0 = x1, y1
                        return total

                    self.assertAlmostEqual(float(Q(val))+pi*float(Q(ang)),
                                           (4*polygon(4096)-polygon(2048))/3, places=6)
            self.assertEqual(seen, {"圆周", "开曲线"})

    def test_cosine_moments_using_gamma_function(self):
        digits = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
        for level in LEVELS:
            seen = set()
            for items in _rows("math2", level, 18):
                row = items[-1]
                stem, ans = row["question"], row["answer"]
                if "Iₙ" in stem:
                    seen.add("有理式")
                    continue
                seen.add("余弦")
                a, limit = map(int, re.search(r"cosⁿ\((\d+)x\).*上限为 π/(\d+)", stem).groups())
                self.assertEqual(2*a, limit)

                def moment(n):
                    return pi**0.5*exp(lgamma((n+1)/2)-lgamma((n+2)/2))/(2*a)

                if level == "basic":
                    n = int(re.search(r"以及 J(\d+)", stem.translate(digits))[1])
                    self.assertIn(f"J₀ = π/{limit}，J₁ = 1/{a}", ans)
                    result = Q(re.search(fr"J{n} = ([^。]+)", ans.translate(digits))[1])
                    self.assertAlmostEqual(float(result), moment(n))
                elif level == "standard":
                    value = pi/int(re.search(r"均为 π/(\d+)", ans)[1])
                    self.assertAlmostEqual(value, 21*moment(21)*moment(20))
                    self.assertAlmostEqual(value, 20000*moment(20000)**2, delta=1.1e-5)
                else:
                    k = int(re.search(r"Jₙ₊(\d+)/Jₙ", stem.translate(digits))[1])
                    value = Q(re.search(r"极限为 ([^。]+)", ans)[1])
                    def scaled(n):
                        return n*(1-moment(n+k)/moment(n))

                    self.assertAlmostEqual(float(value), 2*scaled(40000)-scaled(20000), delta=1e-5)
            self.assertEqual(seen, {"有理式", "余弦"})

    def test_print_new_families_with_and_without_solutions(self):
        from io import BytesIO
        from pypdf import PdfReader
        from deeptutor.services.practice.paper_print import render_paper

        for subject in SUBJECTS:
            for level in LEVELS:
                rows = next(items for items in _rows(subject, level, 24)
                            if any(i["topic"] == "常微分方程" and "y″" not in i["question"] for i in items)
                            and ("路径无关" in items[-1]["question"] or "Jₙ" in items[-1]["question"]))
                items = [dict(q, number=str(i+1)) for i, q in enumerate(rows)]
                sheet = dict(title="原创高数", year=2027, subject=subject,
                             items=items, total=sum(q["points"] for q in items))
                for solutions in (False, True):
                    pdf = PdfReader(BytesIO(render_paper(sheet, solutions=solutions)))
                    text = "".join(p.extract_text() for p in pdf.pages)
                    self.assertNotIn("�", text)
                    self.assertEqual(text.count("参考答案"), len(items) if solutions else 0)

    def test_rejects_broken_integral_verifier(self):
        with patch.object(calc, "_integral", return_value=-1e6):
            with self.assertRaisesRegex(ValueError, "验算"):
                calc.build(0, "math2", "standard")


if __name__ == "__main__":
    unittest.main()
