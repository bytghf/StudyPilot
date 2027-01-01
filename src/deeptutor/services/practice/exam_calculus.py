"""原创高数纸卷，纯本机生成。按知识边界区分卷种，先校验再返回。"""

from __future__ import annotations

from decimal import Decimal, localcontext
from fractions import Fraction as Q
from math import comb, cos, exp, expm1, factorial, fsum, isclose, log1p, pi, sin
from random import Random


def _check(value, reference, tol=1e-7):
    if not isclose(float(value), float(reference), rel_tol=tol, abs_tol=tol):
        raise ValueError("高等数学题验算不一致，未生成试题。")


def _integral(f, a=0, b=1, n=160):
    """复合辛普森公式，独立核对积分的数值，不用于产生标准答案。"""
    step = (b - a) / n
    total = fsum((2 if i % 2 == 0 else 4) * f(a + i * step) for i in range(1, n))
    return step * (f(a) + total + f(b)) / 3


def _sup(i):
    return str(i).translate(str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹"))


def _sub(i):
    return str(i).translate(str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉"))


def _coef(n):
    return "" if n == 1 else str(n)


def _power(x, n):
    return x if n == 1 else x + _sup(n)


def _row(kind, points, topic, question, answer, explanation):
    return dict(kind=kind, points=points, topic=topic, question=question,
                answer=str(answer), explanation=explanation)


def _verify_value(label, transform, expected):
    """把每个备选值代回题设的必要等式，精确比较两个有理数。"""
    def judge(value):
        actual = transform(Q(value))
        match = actual == expected
        return match, f"{label}为 {actual}" + ("" if match else f"，应为 {expected}")

    return judge


def _choice(rng, topic, stem, result, explanation, *wrong, judge):
    values = [result]
    for candidate in wrong:
        if candidate not in values:
            values.append(candidate)
        if len(values) == 4:
            break
    if len(values) != 4 or len(set(map(str, values))) != 4:
        raise ValueError("高数选择题备选项重复。")
    rng.shuffle(values)
    lines = [stem, *(f"{key}. {item}" for key, item in zip("ABCD", values))]
    for letter, option in zip("ABCD", values):
        ok, reason = judge(option)
        if ok != (option == result):
            raise ValueError("高数选项与验算条件不符。")
        explanation += f"\n{letter}. {'正确' if ok else '错误'}（{option}）。{reason}。"
    return _row("选择题", 5, topic, "\n".join(lines), "ABCD"[values.index(result)], explanation)


def _num(rng, topic, stem, value, reference, explanation, *wrong, judge):
    _check(value, reference)
    return _choice(rng, topic, stem, value, explanation,
                   *wrong, -value, 2 * value, value + 1, value - 1, value + 2, judge=judge)


def _blank(topic, stem, value, reference, explanation):
    _check(value, reference)
    return _row("填空题", 5, topic, stem + " ______。", value, explanation)


def _long(topic, question, answer, steps):
    scores = [mark for mark, _ in steps]
    detail = "\n".join(f"{text}（{mark} 分）" for mark, text in steps)
    return _row("解答题", sum(scores), topic, question, answer, detail)


def _limit(rng, level):
    a, b = rng.randint(2, 5), rng.randint(2, 6)
    t = rng.randrange(2)
    with localcontext() as ctx:
        ctx.prec = 65

        def quotient(x):
            z = a * x
            if level == 0:
                return ((1 + z).ln() if t else (1 + z).sqrt() - 1) / (b * x)
            if level == 1:
                return (((1 + 2*z + b*x*x).sqrt() - 1 - z) if t else z.exp() - 1 - z) / x**2
            sine = sum((-1)**i * z**(2*i+1) / factorial(2*i+1) for i in range(8))
            if t:
                return (sine.exp() - 1 - z - z*z/2) / x**4
            return ((1 + z).ln() - sine + z*z/2) / x**3

        h = Decimal("1e-9")
        ref = (quotient(h) + quotient(-h)) / 2
    if level == 0:
        text = f"ln(1 + {a}x)" if t else f"[√(1 + {a}x) − 1]"
        expression = f"{text} / ({b}x)"
        value = Q(a, b if t else 2*b)
        detail = f"分子在零点取零，极限等于分子在零点的导数除以 {b}，得 {value}。"
    elif level == 1 and t:
        expression = f"[√(1 + {2*a}x + {b}x²) − 1 − {a}x] / x²"
        value = Q(b - a*a, 2)
        detail = f"乘以共轭式后分子为 ({b} − {a}²)x²。约去 x²，余下分母趋于 2，得 {value}。"
    elif level == 1:
        expression = f"[exp({a}x) − 1 − {a}x] / x²"
        value = Q(a*a, 2)
        detail = f"指数函数的常数项与一次项已抵消。二次项系数为 {a}²/2，即 {value}。"
    elif t:
        expression = f"[exp(sin({a}x)) − 1 − {a}x − {a*a}x²/2] / x⁴"
        value = Q(-a**4, 8)
        detail = (f"令 u = {a}x。将 sin u = u − u³/6 + o(u⁴) 代入指数函数的四阶展开。"
                  f"三次项抵消，四次项系数为 1/24 − 1/6 = −1/8，极限为 {value}。")
    else:
        expression = f"[ln(1 + {a}x) − sin({a}x) + {a*a}x²/2] / x³"
        value = Q(a**3, 2)
        detail = (f"令 u = {a}x。对数的三次项为 u³/3，正弦的三次项为 −u³/6。"
                  f"低阶项相消，故极限为 {a}³/2 = {value}。")
    if level == 0:
        test = _verify_value(f"乘回 {b} 得分子一次项系数", lambda z: b*z, a if t else Q(a, 2))
    elif level == 1:
        test = _verify_value("还原分子二阶导数", lambda z: 2*z, b-a*a if t else a*a)
    elif t:
        test = _verify_value("还原 u⁴ 项系数", lambda z: z/a**4, Q(-1, 8))
    else:
        test = _verify_value("还原 u³ 项系数", lambda z: z/a**3, Q(1, 2))
    return _num(rng, "函数极限", f"当 x → 0 时，{expression} 的极限是", value, ref, detail,
                0, -value, value * 2, judge=test)


def _inverse(rng, level):
    a, b, c = rng.randint(2, 4), rng.randint(2, 5), rng.randint(1, 3)
    d = rng.choice([0, rng.randint(2, 4)])
    relation = f"y = t + {d}t²" if d else "y = t"
    order = level + 1
    stem = (f"在 t = 0 附近，由 x = {a}t + {b}t² + {_coef(c)}t³ 和 {relation} 确定 y = g(x)。"
            f"g 在 x = 0 处的 {order} 阶导数是")
    first = Q(1, a)
    second = (2*d - 2*b*first) / (a*a)
    third = -(6*a*b*second + 6*c*first) / a**3
    value = (first, second, third)[level]
    detail = f"对 g(x(t)) = {relation[4:]} 求导并代入 t = 0，得 {a}g′(0) = 1。"
    if level:
        detail += f"再求导，{a*a}g″(0) + {2*b}g′(0) = {2*d}。"
    if level == 2:
        detail += f"三阶关系为 {a**3}g‴(0) + {6*a*b}g″(0) + {6*c}g′(0) = 0。"
    with localcontext() as context:
        context.prec = 65
        h = Decimal("1e-9")

        def sample(x):
            t = x / a
            for _ in range(6):
                t -= (a*t + b*t*t + c*t**3 - x) / (a + 2*b*t + 3*c*t*t)
            return t + d*t*t

        odd = sample(h) - sample(-h)
        ref = (odd/(2*h), (sample(h) + sample(-h))/h**2,
               (sample(2*h) - sample(-2*h) - 2*odd)/(2*h**3))[level]
    lhs = (lambda z: a*z, lambda z: a*a*z+2*b*first,
           lambda z: a**3*z+6*a*b*second+6*c*first)[level]
    test = _verify_value(f"代入 {order} 阶关系，左边", lhs, (1, 2*d, 0)[level])
    return _num(rng, "复合函数求导", stem, value, ref, detail + f"解得 {value}。",
                -value, first, second, -first, 0, judge=test)


def _symmetry(rng, level):
    a = rng.randint(2, 7)
    n = rng.randint(2, 5)
    if level == 0:
        stem = f"定积分 ∫₀¹ {a}x(1 + x²){_sup(n)} dx 的值是"
        value = Q(a * (2**(n+1) - 1), 2*(n+1))
        ref = _integral(lambda x: a*x*(1+x*x)**n)
        detail = f"令 t = 1 + x²，原式为 {a}/2 乘以 t{_sup(n)} 在 [1, 2] 上的积分，得 {value}。"
    else:
        logistic = rng.randrange(2)
        function = (f"1/[1 + exp({n}(2x − 1))]" if logistic
                    else f"x{_sup(n)}/[x{_sup(n)} + (1 − x){_sup(n)}]")
        weight = f"{a} + x(1 − x)" if level == 1 else f"{a} + x²(1 − x)²"
        stem = f"设 h(x) = {function}。定积分 ∫₀¹ [{weight}]h(x) dx 的值是"
        mean = Q(1, 6) if level == 1 else Q(1, 30)
        value = (a + mean) / 2

        def integrand(x):
            part = 1 / (1 + exp(n*(2*x - 1))) if logistic else x**n / (x**n + (1-x)**n)
            return (a + (x*(1-x))**level) * part

        ref = _integral(integrand)
        detail = ("将 x 换为 1 − x，方括号不变，且 h(x) + h(1 − x) = 1。"
                  f"两式相加，展开多项式逐项积分，得原式为 ({a} + {mean})/2 = {value}。")
    if level == 0:
        test = _verify_value(f"除去系数 {a}/2 后的幂积分", lambda z: 2*z/a, Q(2**(n+1)-1, n+1))
    else:
        test = _verify_value("对称相加再扣除常数项，余量", lambda z: 2*z-a, mean)
    return _num(rng, "定积分", stem, value, ref, detail, 2*value, value/2, Q(a, 2), judge=test)


def _mixed(rng, level):
    a, b, c = rng.randint(2, 5), rng.randint(2, 5), rng.randint(1, 5)
    logarithm = rng.randrange(2)
    sign = -1 if logarithm else 1
    op = "ln(1 + u)" if logarithm else "exp(u)"
    fun = log1p if logarithm else exp
    if level == 0:
        expr = f"{a}xy + {b}x² + {_coef(c)}y²"
        value = a
        detail = f"先对 x 求导，得 {a}y + {2*b}x，再对 y 求导，得 {a}。"
        text = expr
        f = lambda x, y: a*x*y + b*x*x + c*y*y
    else:
        term = f"{a}x + {b}y + {_coef(c)}xy"
        if level == 1:
            value = c + sign*a*b
            text = f"{op}，其中 u = {term}"
            f = lambda x, y: fun(a*x + b*y + c*x*y)
            detail = (f"记外层函数为 h。原点处有 h′(0) = 1，h″(0) = {sign}。"
                      f"混合偏导为 h″(0) × {a} × {b} + h′(0) × {c} = {value}。")
        else:
            text = f"(1 + x − y) · {op}，其中 u = {term}"
            f = lambda x, y: (1+x-y)*fun(a*x + b*y + c*x*y)
            value = c + sign*a*b + b - a
            detail = (f"外层函数在零点的一、二阶导数分别为 1、{sign}。先求复合部分混合偏导，"
                      f"得 {c + sign*a*b}，再按乘积法则加上 {b} − {a}，得 {value}。")
    h = 0.00002
    ref = (f(h, h) + f(-h, -h) - f(h, -h) - f(-h, h)) / (4*h*h)
    _check(value, ref, 2e-6)
    if level == 0:
        test = _verify_value("以此作 xy 系数，f(1,1)", lambda z: z+b+c, a+b+c)
    else:
        cross = b-a if level == 2 else 0
        test = _verify_value("扣除其余项后 h″(0) 的贡献", lambda z: z-c-cross, sign*a*b)
    return _choice(rng, "多元函数微分", f"设 f(x,y) = {text}。在原点处 ∂²f/(∂x∂y) 等于",
                   value, detail, c, a*b, c - sign*a*b, 0, value + 1, value - 1, value + 2, judge=test)


def _series(rng, level):
    c, r = rng.randint(2, 6), rng.randint(2, 5)
    flip = rng.randrange(2) if level else 0
    power = (2, 1, 2)[level]
    z = f"({c} − x)/{r}" if flip else f"(x − {c})/{r}"
    action = "对 x 逐项求导后所得" if level == 2 else "此"
    stem = (f"令 t = {z}，考虑按 n 从 1 至无穷求和的幂级数 ∑ tⁿ/{_power('n', power)}。"
            f"{action}级数的收敛域是")
    low, high = c - r, c + r
    choices = [f"{l}{low}, {high}{h}" for l in ("(", "[") for h in (")", "]")]
    if not level:
        interval = choices[3]
        detail = "根值判别给出 |t| < 1 时绝对收敛。两端的绝对值级数都是平方倒数和，故都收敛。"
    else:
        interval = choices[1 if flip else 2]
        detail = ("逐项求导后通项为常数乘以 tⁿ⁻¹/n。" if level == 2 else "")
        detail += ("半径由 |t| = 1 决定。t = 1 时为非零常数乘调和级数，发散。"
                   "t = −1 时为交错调和型，收敛。将两端分别代回 x 即可。")
    # 在两个端点重建通项的符号和幂次，另行判定端点是否纳入。
    for x, side in ((low, 0), (high, -1)):
        t = (c - x if flip else x - c) // r
        degree = power - int(level == 2)
        _check(interval[side] in "[]", degree > 1 or t < 0)
    def endpoints(option):
        errors = []
        for x, side in ((low, 0), (high, -1)):
            includes = option[side] in "[]"
            converges = not level or (x == high if flip else x == low)
            if includes != converges:
                errors.append(f"{x} 处发散却被纳入" if includes else f"{x} 处收敛却被排除")
        good = ("两个端点都收敛" if not level else
                f"只含收敛端点 {high if flip else low}，排除 {low if flip else high}")
        return not errors, "，".join(errors) or good

    return _choice(rng, "幂级数", stem, interval, detail, *choices, judge=endpoints)


def _vector(rng, level):
    a, b, c = rng.randint(2, 5), rng.randint(1, 4), rng.randint(2, 5)
    if level == 2:
        stem = (f"曲面 z = {a}x² + {_coef(b)}y 和平面 x + {c}y = 1 在点 P(1,0,{a}) 相交。"
                "交线在 P 处的切向量中，若第二个分量为 1，则第三个分量为")
        value = b - 2*a*c
        detail = (f"取 y 为参数，由平面方程得 x = 1 − {c}y。代入曲面并对 y 求导，"
                  f"在 y = 0 处得 {b} − {2*a*c} = {value}。")
        # 法向量 (2a,b,-1) 与 (1,c,0) 的叉积归一至第二分量为 1。
        ref = (2*a*c - b) / (-1)
        return _num(rng, "空间解析几何", stem, value, ref, detail, b, -value, b + 2*a*c,
                    judge=_verify_value(f"与法向量 ({2*a},{b},−1) 的内积", lambda z: -2*a*c+b-z, 0))
    if level:
        start = f"曲面 z = {a}x² + {_coef(b)}y² 在 (1,1,{a+b}) 处的切平面"
        p, q, r = 2*a, 2*b, a+b
        detail = f"由两偏导得到切平面 {p}x + {q}y − z = {r}。"
    else:
        start = f"平面 {a}x + {_coef(b)}y − z = {c}"
        p, q, r = a, b, c
        detail = ""
    total = p*p + q*q + 1
    value = Q(r*r, total)
    foot = [Q(k*r, total) for k in (p, q, -1)]
    ref = sum(x*x for x in foot)
    stem = f"原点到{start}的距离的平方是"
    detail += f"用常数项的平方除以法向量长度的平方，得到 {r*r}/{total}。"
    return _num(rng, "空间解析几何", stem, value, ref, detail, Q(r, total), Q(total, r*r), r*r,
                judge=_verify_value(f"乘以法向量模方 {total} 后分子", lambda z: total*z, r*r))


def _roots(rng, level):
    a = rng.randint(2, 5)
    factor = rng.choice([-3, -2, -1, 1, 2, 3])
    value = factor * a**3
    start = f"令 f(t) = t³ − {3*a*a}t。"
    formula = ("f(x)", "f(x)", "f(x + 1/x − 2)")[level]
    domain = "全体实数" if not level else "正实数"
    stem = f"{start}在{domain}范围内，方程 {formula} = {value} 有多少个不同的解？"
    peak = 2*a**3
    detail = f"f′(t) = 3(t² − {a*a})。"
    if not level:
        count = 3 if abs(value) < peak else 2 if abs(value) == peak else 1
        detail += f"极大值为 {peak}，极小值为 −{peak}，分三个单调区间统计交点，极值点不重复计数。"
    else:
        count = 1 if value > 0 or value == -peak else 2 if value > -peak else 0
        detail += f"当 t > 0，函数从 0 递减至 −{peak} 再递增至无穷，有 {count} 个正根。"
        if level == 2:
            detail += ("又 t = x + 1/x − 2 ≥ 0。t = 0 不是根，每个正根都对应两个"
                       "互为倒数的正解。")
            count *= 2
    # 在临界点间分别判符号变化，另计恰好落在临界点的根。
    knots = [-10*a, -a, a, 10*a] if not level else [0, a, 10*a]
    signs = [x**3 - 3*a*a*x - value for x in knots]
    ref = sum(z == 0 for z in signs) + sum(x*y < 0 for x, y in zip(signs, signs[1:]))
    def root_count(option):
        if level == 2 and option % 2:
            return False, f"{option} 个解无法配对，正解互为倒数且不等于 1"
        given = option//2 if level == 2 else option
        if given != ref:
            unit = "对互为倒数的解" if level == 2 else "个不同根"
            return False, f"按单调段计数，{'多' if given > ref else '少'}了 {abs(given-ref)} {unit}"
        endpoint = sum(z == 0 for z in signs)
        return True, (f"{ref} 个正 t 各给出两个解" if level == 2 else
                      f"区间内有 {ref-endpoint} 个根，另有 {endpoint} 个极值点根")

    return _num(rng, "导数与零点", stem, count, ref * (2 if level == 2 else 1),
                detail + f"故共 {count} 个解。", 0, 1, 2, 3, 4, judge=root_count)


def _improper(rng, level):
    n = rng.randint(2, 5)
    m = 1 if not level else rng.randint(2, 4)
    log_factor = level == 2
    weight = " ln(1 + x)" if log_factor else ""
    stem = (f"p 为整数。使 x^p{weight} / {_power('(1 + x' + _sup(n) + ')', m)}"
            " 在 (0, +∞) 上的反常积分收敛的 p 共有几个？")
    lower = -1 if log_factor else 0
    upper = n*m - 2
    value = upper - lower + 1
    ref = sum(i + int(log_factor) > -1 and i - n*m < -1 for i in range(-3, n*m + 3))
    detail = ("在零点 ln(1 + x) 与 x 等价，" if log_factor else "在零点分母趋于 1，")
    detail += f"故整数 p 至少为 {lower}。无穷远处幂次为 p − {n*m}，"
    detail += ("即使在临界幂次 −1，乘上对数后积分仍然发散。" if log_factor else "它必须小于 −1。")
    detail += f"所以 p 至多为 {upper}，共有 {value} 个。"
    def powers(option):
        end = lower+option-1
        if end < upper:
            return False, f"从 {lower} 起计会漏掉可取的 p = {end+1}"
        if end > upper:
            return False, f"从 {lower} 起会数到 p = {end}，无穷远处幂次 {end-n*m} 导致发散"
        return True, f"从 {lower} 数到 {upper}，两端均取到"

    return _num(rng, "反常积分", stem, value, ref, detail, value+1, value-1, n*m+2, judge=powers)


def _trig(rng, level):
    n = rng.randint(1, 3)
    m = level
    a, b = 2*n + 1, 2*m + 1
    stem = (f"函数 sin{_sup(a)} x · {_power('cos', b)} x 在 [0, π/2] 上的定积分是")
    value = Q(factorial(n) * factorial(m), 2*factorial(n+m+1))
    ref = _integral(lambda x: sin(x)**a * cos(x)**b, 0, pi/2)
    detail = (f"令 t = sin² x，原式为 t^{n}(1 − t)^{m} 在 [0, 1] 上积分的一半。"
              f"展开后逐项积分，得到 {value}。")
    expanded = sum(Q((-1)**j*comb(m, j), n+j+1) for j in range(m+1))
    return _num(rng, "换元积分", stem, value, ref, detail, 2*value, Q(1, a+1), Q(1, b+1),
                judge=_verify_value("加倍后对应的多项式积分", lambda z: 2*z, expanded))


def _tangent(rng, level):
    a, b = rng.randint(2, 5), rng.randint(2, 6)
    f = lambda x: x**a * exp(b*(x-1))
    head = f"设 f(x) = x{_sup(a)} exp({b}(x − 1))。"
    slope = a + b
    h = 0.0001
    numeric = (f(1+h) - f(1-h)) / (2*h)
    detail = f"f(1) = 1。对数求导得 f′(1) = {slope}。"
    if level == 0:
        stem = head + "曲线在 x = 1 处的切线与 x 轴交点的横坐标为"
        value, ref = Q(slope-1, slope), 1 - 1/numeric
        detail += f"令切线上的纵坐标为零，得到 1 − 1/{slope}。"
    elif level == 1:
        stem = head + "曲线在 x = 1 处的法线与 y 轴交点的纵坐标为"
        value, ref = Q(slope+1, slope), 1 + 1/numeric
        detail += f"法线斜率为 −1/{slope}。令横坐标为零，得到 1 + 1/{slope}。"
    else:
        stem = head + "设 L(x) 为 x = 1 处切线的纵坐标。当 x → 1 时，[f(x) − L(x)]/(x − 1)² 的极限是"
        value = Q(slope**2 - a, 2)
        ref = (f(1+h) + f(1-h) - 2*f(1)) / (2*h*h)
        detail += f"再求导得 f″(1) = {slope}² − {a}。切线抵消常数和一次项，极限为 {value}。"
    _check(value, ref, 2e-6)
    test = (_verify_value("代入切线得纵坐标", lambda z: 1+slope*(z-1), 0),
            _verify_value("由截距反推法线斜率", lambda z: 1-z, Q(-1, slope)),
            _verify_value("还原 f″(1)", lambda z: 2*z, slope*slope-a))[level]
    return _choice(rng, "导数的应用", stem, value, detail, Q(1, slope), slope, -value, 1,
                   judge=test)


def _upper(rng, level):
    a, n = rng.randint(2, 5), rng.randint(2, 4)
    m = rng.randint(2, 4)
    if not level:
        stem = f"函数 F(x) = ∫₀ˣ ({a} + t{_sup(n)}) dt 在 x = 1 处的导数为"
        value = a + 1
        f = lambda x: a*x + x**(n+1)/(n+1)
        detail = f"由积分上限求导公式，把 t 换为 1，得 {value}。"
    elif level == 1:
        stem = f"函数 F(x) = ∫₀ˣ (x{_sup(m)} + {a}t{_sup(n)}) dt 在 x = 1 处的导数为"
        value = m + 1 + a
        f = lambda x: x**(m+1) + a*x**(n+1)/(n+1)
        detail = f"先积分得 x{_sup(m+1)} + {a}x{_sup(n+1)}/{n+1}，求导代入 1 得 {value}。"
    else:
        stem = f"设 F(x) = ∫₀ˣ (x − t)²(1 + {a}t{_sup(n)}) dt，则 F″(1) 为"
        value = 2 + Q(2*a, n+1)
        f = lambda x: x**3/3 + 2*a*x**(n+3)/((n+1)*(n+2)*(n+3))
        detail = f"连续两次对 x 求导，边界项均为零，得 F″(x) = 2∫₀ˣ (1 + {a}t{_sup(n)}) dt。代入 1 得 {value}。"
    h = 0.00005
    ref = ((f(1+h) - 2*f(1) + f(1-h))/h**2 if level == 2
           else (f(1+h) - f(1-h))/(2*h))
    return _blank("变上限积分", stem, value, ref, detail)


def _minimum(rng, level):
    a, b, c = rng.randint(2, 5), rng.randint(2, 4), rng.randint(1, 9)
    if level == 0:
        stem = f"函数 x² + y² − {2*a}x + {2*b}y + {c} 的最小值为"
        value = c - a*a - b*b
        ref = a*a + b*b - 2*a*a - 2*b*b + c
        detail = f"配方后两个平方项在 ({a}, −{b}) 同时为零，常数项为 {value}。"
    else:
        form = f"(x + y)² + (x − {a}y)² − {2*b}(x + y) + {_coef(c)}(x − {a}y)"
        stem = f"设 u = {form}。"
        x = (a*b - c/2)/(a+1)
        y = b - x
        value = -b*b - Q(c*c, 4)
        actual = (x+y)**2 + (x-a*y)**2 - 2*b*(x+y) + c*(x-a*y)
        detail = (f"令 s = x + y，t = x − {a}y。变换可逆，配方得 s = {b}、"
                  f"t = −{c}/2 时 u 最小，最小值为 {value}。")
        if level == 1:
            stem += "当 x、y 取遍实数时，u 的最小值为"
            ref = actual
        else:
            stem += "若 x、y 满足 x + y = 2(x − " + str(a) + "y)，则 u 的最小值为"
            t = Q(4*b - c, 10)
            value = -5*t*t
            y = float(t)/(1+a)
            x = 2*float(t) - y
            ref = (x+y)**2 + (x-a*y)**2 - 2*b*(x+y) + c*(x-a*y)
            detail = (f"令 t = x − {a}y，则 x + y = 2t，任意实数 t 均可取。"
                      f"代入得 5t² + ({c} − {4*b})t，顶点在 t = {t}，最小值为 {value}。")
    return _blank("多元函数极值", stem, value, ref, detail)


def _volume(rng, level, math1):
    a, n = rng.randint(2, 4), level + 1
    if math1:
        k = 2*n + 3
        stem = (f"球体 Ω 满足 x² + y² + z² ≤ {a*a}。将 (x² + y² + z²){_sup(n)} "
                "在 Ω 上作三重积分，所得积分值除以 π 为")
        value = Q(4*a**k, k)
        detail = (f"球坐标下被积函数为 r{_sup(2*n)}。合并体积元并积掉角变量，"
                  f"除以 π 后为 4∫₀{_sup(a)} r{_sup(k-1)} dr，即 {value}。")
        # 独立按柱面分层再对半径积分，先积径向，余下为多项式。
        ref = _integral(lambda z: (a**(2*n+2) - z**(2*n+2))/(n+1), -a, a, 512)
        topic = "三重积分"
    else:
        p = rng.randint(2, 4)
        axis = ("x 轴", "y 轴", f"直线 y = {a}")[level]
        stem = (f"将 0 ≤ x ≤ 1、0 ≤ y ≤ x{_sup(p)} 的区域绕{axis}旋转一周，"
                "所得体积除以 π 为")
        if level == 0:
            value = Q(1, 2*p+1)
            ref = _integral(lambda x: x**(2*p))
            detail = f"垂直于 x 轴的截面是圆，半径为 x{_sup(p)}。对半径平方积分得到 {value}。"
        elif level == 1:
            value = Q(2, p+2)
            ref = _integral(lambda t: (1 - t*t)*p*t**(p-1))
            detail = f"按柱壳法，消去 π 后积分为 2∫₀¹ x{_sup(p+1)} dx，得 {value}。"
        else:
            value = Q(2*a, p+1) - Q(1, 2*p+1)
            ref = _integral(lambda x: a*a - (a - x**p)**2)
            detail = (f"圆环的外半径为 {a}，内半径为 {a} − x{_sup(p)}。"
                      f"对半径平方之差积分得 {2*a}/{p+1} − 1/{2*p+1} = {value}。")
        topic = "旋转体体积"
    return _blank(topic, stem, value, ref, detail)


def _implicit(rng, level):
    a, b = rng.randint(2, 5), rng.randint(2, 5)
    m, n = rng.randint(2, 4), rng.randint(2, 4)
    stem = (f"在 (1,1) 附近由 x{_sup(m)}y{_sup(n)} + {a}x + {b}y = {1+a+b} "
            "确定隐函数 y = y(x)。")
    slope = -Q(m+a, n+b)
    detail = f"等式两边求导，在 (1,1) 处有 {m+a} + {n+b}y′(1) = 0，得 y′(1) = {slope}。"

    def solve(x):
        y = 1.0
        for _ in range(8):
            y -= (x**m*y**n + a*x + b*y - 1-a-b)/(n*x**m*y**(n-1)+b)
        return y

    h = 0.0001
    ref = (solve(1+h) - solve(1-h))/(2*h)
    if level == 0:
        stem += "则 y′(1) 为"
        value = slope
    elif level == 1:
        stem += "则 x²y(x) 在 x = 1 处的导数为"
        value = 2 + slope
        ref += 2
        detail += f"用乘积法则得 2 + y′(1) = {value}。"
    else:
        stem += "则 y″(1) 为"
        value = -(m*(m-1) + 2*m*n*slope + n*(n-1)*slope*slope)/(n+b)
        detail += (f"再求导，得 {m*(m-1)} + {2*m*n}y′(1) + {n*(n-1)}[y′(1)]²"
                   f" + {n+b}y″(1) = 0，解得 {value}。")
        ref = (solve(1+h)+solve(1-h)-2)/h**2
    _check(value, ref, 5e-7)
    return _row("填空题", 5, "隐函数", stem + " ______。", value, detail)


def _sequence(rng, level):
    a, b = rng.randint(2, 5), rng.randint(1, 5)
    prefix = f"设正数列满足 x₁ = {b}，xₙ₊₁ = xₙ/(1 + {a}xₙ)。"
    detail = f"取倒数得等差数列，故 1/xₙ = 1/{b} + {a}(n − 1)。"
    if level == 0:
        stem = f"{prefix}则 n 趋于无穷时，nxₙ 的极限为"
        value = Q(1, a)
    elif level == 1:
        stem = f"{prefix}则 n 趋于无穷时，n({a}nxₙ − 1) 的极限为"
        value = 1 - Q(1, a*b)
    else:
        stem = f"{prefix}则 n 趋于无穷时，n²(xₙ − xₙ₊₁) 的极限为"
        value = Q(1, a)
        detail += f"又 xₙ − xₙ₊₁ = {a}xₙxₙ₊₁。"
    k = 10**9
    x = Q(b, 1 + (k - 1)*a*b)
    ref = (k*x, k*(a*k*x-1), k*k*(x - x/(1+a*x)))[level]
    return _blank("数列极限", stem, value, ref, detail + f"代入并保留最高次项，极限为 {value}。")


def _bound(rng, level):
    a = rng.randint(2, 6)
    logarithm = rng.randrange(2)
    expression = (f"{a}x − ln(1 + {a}x)" if logarithm
                  else f"1 − (1 + {a}x)exp(−{a}x)")
    h = f"1/(1 + {a}x)" if logarithm else f"exp(−{a}x)"
    f = lambda x: a*x - log1p(a*x) if logarithm else 1 - (1+a*x)*exp(-a*x)
    g = lambda x: 1/(1+a*x) if logarithm else exp(-a*x)
    C = Q(a*a, 2)
    L = Q(a**3, 3)
    intro = f"设 f(x) = {expression}，x ≥ 0。"
    deriv = f"记 h(x) = {h}。求导得 f′(x) = {a*a}x h(x)，其中 h 在 [0, +∞) 正且严格递减。"
    key = f"由 f(0) = 0，令 t = xu，得 f(x)/x² = {a*a}∫₀¹ u h(xu) du。"
    limit = (f"对 x > 0，该比值在 {C}h(x) 与 {C} 之间。令 x 趋于 0，由夹逼得上确界为 {C}。")
    for x in (0.25, 1, 2):
        _check(f(x), a*a*x*x*_integral(lambda t: t*g(t*x), n=512))
    _check(C, a*a*_integral(lambda u: u))
    if level == 0:
        question = (intro + "\n（1）求导并讨论 f 的单调性。（4 分）\n"
                    f"（2）证明当 x > 0 时，0 < f(x) < {a*a}x²/2。（6 分）")
        answer = f"f 在 [0, +∞) 上严格递增。所证不等式在 x > 0 时成立。"
        steps = [(4, deriv + "在正半轴导数为正，故 f 严格递增。"),
                 (3, "因 f(0) = 0，所以 x > 0 时 f(x) > 0。"),
                 (3, f"对 0 < t < x，有 f′(t) < {a*a}t。在 [0, x] 上积分即得上界。")]
    elif level == 1:
        question = (intro + "\n（1）证明 f(x)/x² 在 x > 0 时严格递减。（6 分）\n"
                    "（2）求使 f(x) ≤ Cx² 对所有 x ≥ 0 成立的最小常数 C。（4 分）")
        answer = f"比值严格递减。最小常数 C = {C}。"
        steps = [(3, deriv + key), (3, "对任意 0 < u ≤ 1，被积函数随 x 增大严格减小，积分也严格减小。"),
                 (4, limit + "故此常数可取，且不能再减小。")]
    else:
        question = (intro + "\n记 bₙ = n²f(1/n)，n 为正整数。"
                    "\n（1）证明 bₙ 严格递增并求其极限 C。（6 分）"
                    "\n（2）求 n(C − bₙ) 在 n 趋于无穷时的极限。（4 分）")
        answer = f"bₙ 严格递增，C = {C}。第二个极限为 {L}。"
        steps = [(3, deriv + key + "当 x = 1/n 时，积分随 n 严格增大。"),
                 (3, limit),
                 (4, f"h(t) = 1 − {a}t + O(t²)。对 f′ 从 0 积到 x 得 "
                  f"f(x) = {a*a}x²/2 − {a**3}x³/3 + O(x⁴)。代入 x = 1/n 即得极限 {L}。")]
        _check(L, a**3*_integral(lambda t: t*t))
    return _long("积分与不等式", question, answer, steps)


def _region(rng, level):
    a, k = rng.randint(2, 4), rng.randint(1, 3)
    intro = f"区域 D 由抛物线 y = x² 与直线 y = {a}x 围成。"
    area = Q(a**3, 6)
    _check(area, _integral(lambda x: a*x-x*x, 0, a))
    cross = f"解 x² = {a}x，得交点 (0,0) 和 ({a},{a*a})。在两交点之间直线在上。"
    vertical = f"0 ≤ x ≤ {a}，x² ≤ y ≤ {a}x"
    horizontal = f"0 ≤ y ≤ {a*a}，y/{a} ≤ x ≤ √y"
    if level == 0:
        question = (intro + "\n（1）求两交点和 D 的面积。（5 分）\n"
                    "（2）将 D 绕 x 轴旋转一周，求所得立体的体积。（7 分）")
        volume = Q(2*a**5, 15)
        _check(volume, _integral(lambda x: (a*x)**2-x**4, 0, a))
        answer = f"交点 (0,0)、({a},{a*a})，面积为 {area}，体积为 ({volume})π。"
        steps = [(2, cross), (3, f"上减下，在 [0, {a}] 上积分，得面积 {a}³/6 = {area}。"),
                 (4, f"垂直于 x 轴切片，外半径为 {a}x，内半径为 x²，截面积为 π({a*a}x² − x⁴)。"),
                 (3, f"积分后得 π({a}⁵/3 − {a}⁵/5) = ({volume})π。")]
    elif level == 1:
        question = (intro + "\n（1）分别按先对 y 积分、先对 x 积分两种次序写出 D 的范围。（6 分）"
                    f"\n（2）求二重积分 ∬_D ({_coef(k)}x + y) dx dy。（6 分）")
        value = Q(k*a**4, 12) + Q(a**5, 15)
        _check(value, _integral(lambda t: 2*t*(k*(t*t-t**4/a**2)/2 + t*t*(t-t*t/a)), 0, a))
        answer = f"先积 y：{vertical}。先积 x：{horizontal}。积分值为 {value}。"
        steps = [(3, cross + f"竖切得 {vertical}。"), (3, f"横切时直线在左，故 {horizontal}。"),
                 (3, f"先积 y 得 {_coef(k)}x({a}x − x²) + ({a*a}x² − x⁴)/2。"),
                 (3, f"再从 0 积到 {a}，得 {k} × {a}⁴/12 + {a}⁵/15 = {value}。")]
    else:
        question = (intro + f"\n令 F(x,y) = cos({_coef(k)}πy/({a}x))，约定 F(0,0) = 0。"
                    "\n（1）写出先对 y 积分的区域范围。说明原点赋值是否影响积分。（4 分）"
                    "\n（2）求 ∬_D F(x,y) dx dy，写出换元及积分步骤。（8 分）")
        val = Q((-1)**k*a**3, k*k)
        w = k*pi/a
        _check(float(val)/pi**2, _integral(lambda x: x*_integral(
            lambda t: cos(w*t), x, a, 96), 0, a, 256))
        answer = f"{vertical}。单点赋值无影响。积分值为 ({val})/π²。"
        steps = [(4, cross + f"故 {vertical}。函数有界，改变单点不影响积分。"),
                 (3, f"固定 x > 0，令 t = y/x，dy = x dt，范围 x ≤ t ≤ {a}。设 w = {_coef(k)}π/{a}。"),
                 (2, f"先积 t，上界正弦为零，得到 −x sin(wx)/w。"),
                 (3, f"对 x 分部积分得 [x cos(wx)/w² − sin(wx)/w³] 在 0 至 {a} 之差，"
                  f"即 {a} cos({_coef(k)}π)/w² = ({val})/π²。")]
    return _long("平面区域与积分", question, answer, steps)


def _first_order(rng, level):
    """基础卷给微分方程，后两档由积分关系恢复初值问题。"""
    a, d, q = rng.randint(3, 5), 2*rng.randint(1, 3), rng.randint(3, 8)
    b = d + q
    c = (a+1)*d//2 if level == 2 else a*d
    power = _power("(1 + x)", a)
    steady = f"{d}(1 + x)" if level == 2 else str(d)
    formula = f"y = {steady} + {q}/{power}"
    equation = f"(1 + x)y′ + {a}y = " + (f"{2*c}(1 + x)" if level == 2 else str(c))
    initial = f"y(0) = {b}"
    factor = f"两边乘以 {_power('(1 + x)', a-1)}，左边为 [{power}y]′。"
    solution = (f"积分得 {power}y = {d}{_power('(1 + x)', a + (level == 2))} + C。"
                f"由初值得 C = {q}，故 {formula}。")
    # 用原积分式验证所给解和初值，避免只对变换后的微分方程自洽。
    def y(x):
        return (d*(1+x) if level == 2 else d) + q/(1+x)**a

    _check(y(0), b)
    for x in (0.25, 1, 3):
        _check((1+x)*y(x) + (a-1)*_integral(y, 0, x, 512),
               b + (c*x*(2+x) if level == 2 else c*x))

    if level == 0:
        question = (f"在 x ≥ 0 上，函数 y 满足 {equation}，{initial}。"
                    "\n（1）求该初值问题的解。（8 分）"
                    "\n（2）讨论解的单调性，并求 x 趋于正无穷时的极限。（4 分）")
        answer = f"{formula}。在 [0, +∞) 上严格递减，极限为 {d}。"
        steps = [(4, factor), (4, solution),
                 (4, f"y′ = −{a*q}/{_power('(1 + x)', a+1)} < 0，且解中第二项趋于 0。")]
    else:
        rhs = f"{b} + {2*c}x + {c}x²" if level == 2 else f"{b} + {c}x"
        question = (f"设 y 在 [0, +∞) 上连续，满足 (1 + x)y(x) + {a-1}∫₀ˣ y(t) dt = {rhs}。"
                    "\n（1）求 y(x)，说明所得解满足原式。（6 分）")
        origin = (f"先令 x = 0 得 {initial}。由原式解出 y 可知它可导，两边求导得 {equation}。")
        steps = [(2, origin), (3, factor + solution),
                 (1, "原式两边之差的导数为零，且初始差为零，故解满足原式。")]
        if level == 1:
            end = rng.randint(1, 4)
            value = Q(q, a-1)*(1-Q(1, (1+end)**(a-1)))
            _check(value, _integral(lambda x: abs(y(x)-d), 0, end, 768))
            question += (f"\n（2）求曲线 y = y(x) 的水平渐近线，及曲线、渐近线与直线"
                         f" x = 0、x = {end} 围成的面积。（6 分）")
            answer = f"{formula}。水平渐近线为 y = {d}，面积为 {value}。"
            steps.extend([(2, f"令 x 趋于正无穷得渐近线 y = {d}，曲线恒在其上方。"),
                          (4, f"面积等于 {q}/{power} 从 0 到 {end} 的积分，"
                           f"即 ({q}/{a-1})(1 − 1/{(1+end)**(a-1)}) = {value}。")])
        else:
            ratio = Q(a*q, d)
            root = float(ratio)**(1/(a+1))
            minimum = Q(d*(a+1), a)
            _check(y(root-1), float(minimum)*root)
            _check((y(root-1+1e-5)-y(root-1-1e-5))/2e-5, 0)
            question += "\n（2）对实数 m，讨论方程 y(x) = m 的不同正根个数。（6 分）"
            answer = (f"{formula}。令 r = ({ratio})^(1/{a+1})，M = ({minimum})r。"
                      f"m < M 时无正根。m = M 或 m ≥ {b} 时有 1 个正根。"
                      f"M < m < {b} 时有 2 个正根。")
            steps.extend([(2, f"y′ = {d} − {a*q}/{_power('(1 + x)', a+1)}，严格递增。"
                           f"令 r = ({ratio})^(1/{a+1}) > 1，导数在 x = r − 1 处由负变正。"),
                          (2, f"最小值 M = {d}r + {q}/r{_sup(a)} = ({minimum})r。"
                           f"因 {initial}，左支在正半轴上的值域是 [M, {b})，右支为 [M, +∞)。"),
                          (2, f"低于 M 时无根，等于 M 时两支交于同一点。M 与 {b} 之间有两根，"
                           f"从 {b} 起仅右支有正根，x = 0 不计。")])
    return _long("常微分方程", question, answer, steps)


def _ode(rng, level):
    a, b, c = rng.randint(2, 4), rng.randint(2, 6), rng.randint(1, 4)
    resonance = rng.randrange(2)
    if resonance:
        operator = f"y″ − {a*a}y"
        rhs = f"−{2*a*b} exp(−{a}x)" if level else "0"
        slope = b - a*c if level else -a*c
        poly = f"{c} + {b}x" if level else str(c)
        rule = f"特征根为 ±{a}，齐次解是 exp({a}x) 和 exp(−{a}x) 的线性组合。"
        rule += (f"右端发生共振，代入 Bx exp(−{a}x)，得到 −{2*a}B = −{2*a*b}，"
                 f"故 B = {b}。" if level else "")
        condition = f"y(0) = {c}，且 y 在 x ≥ 0 有界"
        derive = f"有界性使增长指数项的系数为零。由初值知衰减指数项的常数系数为 {c}。"
        b1, b2 = (b if level else 0), 0
    else:
        operator = f"y″ + {2*a}y′ + {a*a}y"
        rhs = f"{2*b} exp(−{a}x)" if level else "0"
        slope = 1
        b1, b2 = a*c + slope, b if level else 0
        poly = f"{c} + {b1}x" + (f" + {b}x²" if level else "")
        rule = f"令 u = exp({a}x)y，两边乘以 exp({a}x)，得 u″ = {2*b2}。"
        condition = f"y(0) = {c}，y′(0) = 1"
        derive = f"u(0) = {c}，u′(0) = 1 + {a*c} = {b1}。连续积分两次得到 u = {poly}。"
    formula = f"y = ({poly})exp(−{a}x)"
    function = lambda x: (c + b1*x + b2*x*x)*exp(-a*x)
    _check(function(0), c)
    h = 0.0001
    for x in (0, 0.25, 1, 2):
        first = (function(x+h)-function(x-h))/(2*h)
        second = (function(x+h)-2*function(x)+function(x-h))/h**2
        lhs = second - a*a*function(x) if resonance else second + 2*a*first + a*a*function(x)
        ref = (-2*a*b if resonance else 2*b)*exp(-a*x) if level else 0
        _check(lhs, ref, 2e-5)
        if not x:
            _check(first, slope, 2e-5)
    question = f"已知微分方程 {operator} = {rhs}。求满足 {condition} 的解"
    if level == 0:
        question += "，并求 y(1)。"
        answer = f"{formula}，y(1) = {c+b1} exp(−{a})。"
        steps = [(4, rule), (5, derive + f"故 {formula}。"), (3, f"代入 x = 1，得 {c+b1} exp(−{a})。")]
    elif level == 1:
        question += "，再求该解曲线在 x = 1 处的切线方程。"
        at_one = c + b1 + b2
        tangent = b1 + 2*b2 - a*at_one
        _check(function(1), at_one*exp(-a))
        _check((function(1+h) - function(1-h))/(2*h), tangent*exp(-a), 2e-5)
        answer = f"{formula}。切线为 y = [{at_one} + ({tangent})(x − 1)]exp(−{a})。"
        steps = [(5, rule), (4, derive + f"故 {formula}。"),
                 (3, f"代入 1 得纵坐标 {at_one} exp(−{a})。用乘积法则得斜率为 "
                  f"({tangent})exp(−{a})，再代入点斜式。")]
    else:
        value = Q(c, a) + Q(b1, a*a) + Q(2*b2, a**3)
        _check(value, _integral(function, 0, 25, 4096))
        question += "，再判断该解在 [0, +∞) 上的反常积分是否收敛。若收敛，求其值。"
        answer = f"{formula}。反常积分收敛，值为 {value}。"
        steps = [(4, rule), (3, derive + f"故 {formula}。"),
                 (3, f"指数衰减使多项式与指数的乘积趋于零。分部积分得 xⁿ exp(−{a}x) "
                  f"在正半轴的积分为 n!/{a}ⁿ⁺¹，其中 n = 0, 1, 2。"),
                 (2, f"按线性性相加，得 {c}/{a} + {b1}/{a*a} + {2*b2}/{a**3} = {value}。")]
    return _long("常微分方程", question, answer, steps)


def _path_integral(rng, level):
    a, b, c = rng.randint(2, 6), rng.randint(2, 6), rng.randint(2, 5)
    r, h = rng.randint(2, 4), rng.randint(2, 5)
    phi = f"({a}/2)x² + {b}xy + ({c}/3)y³"
    if level < 2:
        question = (f"设 P = {a}x + λy，Q = {b}x + {c}y²，λ 为实常数。"
                    "\n（1）求使 ∫ (P dx + Q dy) 在全平面上与路径无关的 λ，"
                    "并求此时满足 φ(0,0) = 0 的势函数 φ。（6 分）")
        answer = f"λ = {b}，φ(x,y) = {phi}。"
        steps = [(3, f"全平面单连通，P、Q 连续可微。路径无关的充要条件为"
                  f" P 对 y 与 Q 对 x 的偏导相等，即 λ = {b}。"),
                 (3, f"对 P 关于 x 积分，加上待定函数 g(y)。比较 y 偏导得 g′(y) = {c}y²，"
                  f"由原点条件确定常数，得 φ = {phi}。")]
        end = r*r
        base = Q(a*r*r, 2) + b*r*end + Q(c*end**3, 3)
        if level == 0:
            question += (f"\n（2）取上述 λ，求沿任意分段光滑曲线从 (0,0) 到 ({r},{end}) "
                         "的该曲线积分。（6 分）")
            answer += f"积分值为 {base}。"
            steps.extend([(3, f"被积式为 dφ，积分等于 φ({r},{end}) − φ(0,0)。"),
                          (3, f"代入两端点得 {a*r*r}/2 + {b*r*end} + {c*end**3}/3 = {base}。")])
            _check(base, _integral(lambda t: (a*t+b*r*t) + r*(b*t+c*(r*t)**2), 0, r))
        else:
            target = b+h
            result = base + Q(h*r**3, 3)
            question += (f"\n（2）改取 λ = {target}，沿抛物线 y = x² 从 (0,0) 到 ({r},{end})，"
                         "求该曲线积分。（6 分）")
            answer += f"改取 λ 后积分值为 {result}。"
            steps.extend([(3, f"此时被积式为 dφ + {h}y dx。全微分部分贡献 {base}。"),
                          (3, f"其余部分为 {h}x² 从 0 到 {r} 的积分，即 {h*r**3}/3，"
                           f"相加得 {result}。")])
            _check(result, _integral(lambda t: a*t + target*t*t + 2*t*(b*t+c*t**4), 0, r))
    else:
        k = 4*rng.randint(1, 2)+1
        end = r+k
        value = Q(c*end**3, 3) - Q(a*r*r, 2)
        angular = Q(h*k, 2)
        question = (f"在去掉原点的平面上，P = {a}x + {b}y − {h}y/(x² + y²)，"
                    f"Q = {b}x + {c}y² + {h}x/(x² + y²)。"
                    "\n（1）比较 P 对 y 和 Q 对 x 的偏导，判断 ∫ (P dx + Q dy) 是否与路径无关，并说明理由。（5 分）"
                    f"\n（2）曲线 C 的参数方程为 x = ρ cos t，y = ρ sin t，ρ = {r} + 2t/π，"
                    f"t 由 0 增至 {k}π/2。求沿 C 的上述积分。（7 分）")
        answer = f"两偏导相同，但积分与路径有关。沿 C 的积分为 {value} + ({angular})π。"
        steps = [(2, f"两偏导都为 {b} + {h}(y² − x²)/(x² + y²)²。"),
                 (3, f"被积式可拆为 dφ + {h}(x dy − y dx)/(x² + y²)，其中 φ = {phi}。"
                  f"沿逆时针单位圆一周，全微分积分为零，余项积分为 {2*h}π，故路径有关。"),
                 (3, f"C 由 ({r},0) 到 (0,{end})，全微分部分为 {c*end**3}/3 − {a*r*r}/2 = {value}。"),
                 (4, f"代入参数得 x dy − y dx = ρ² dt，余项为 {h} dt。"
                  f"用连续转角 {k}π/2 积分，得总值 {value} + ({angular})π。")]

        def direct(t):
            radius = r + 2*t/pi
            x, y = radius*cos(t), radius*sin(t)
            dx, dy = 2*cos(t)/pi - y, 2*sin(t)/pi + x
            return ((a*x+b*y-h*y/(x*x+y*y))*dx + (b*x+c*y*y+h*x/(x*x+y*y))*dy)

        _check(float(value) + float(angular)*pi, _integral(direct, 0, k*pi/2, 2048))
    return _long("曲线积分", question, answer, steps)


def _green(rng, level):
    a, b, r = rng.randint(2, 6), rng.randint(2, 5), rng.randint(2, 4)
    u, v = (0, 0) if not level else (rng.randint(1, 3), rng.randint(1, 3))
    left = (f"{a}y", f"{a}xy", f"{a}x²y")[level]
    right = (f"{b}x", f"{b}xy", f"{b}xy²")[level]
    s = 1 if rng.randrange(2) else -1
    orientation = "逆时针" if s == 1 else "顺时针"
    question = (
        f"C 为圆心 ({u},{v})、半径 {r} 的圆周，沿{orientation}方向绕行一周。"
        f"设 P = exp(x) − {left}，Q = cos y + {right}。"
        "\n（1）求 Q 对 x 的偏导与 P 对 y 的偏导之差。（4 分）"
        "\n（2）计算沿 C 的曲线积分 ∮ (P dx + Q dy)，并说明方向如何影响符号。（8 分）"
    )
    if level == 0:
        curl = str(a+b)
        coefficient = s*r*r*(a+b)
        detail = f"被积函数为常数 {a+b}，乘以圆盘面积 {r*r}π。"
    elif level == 1:
        curl = f"{a}x + {b}y"
        coefficient = s*r*r*(a*u+b*v)
        detail = (f"平移至圆心后，两个一次项在圆盘上积分均为零，只留下圆心处函数值 "
                  f"{a*u+b*v} 乘以面积 {r*r}π。")
    else:
        curl = f"{a}x² + {b}y²"
        coefficient = s*(r*r*(a*u*u+b*v*v) + Q((a+b)*r**4, 4))
        detail = (f"令 X = x − {u}，Y = y − {v}，奇次项积分为零。由对称性及极坐标，"
                  f"X² 和 Y² 在圆盘上的积分都为 {r}⁴π/4，常数项为 {a*u*u+b*v*v}。")

    def direct(t):
        x, y = u + r*cos(t), v + r*sin(t)
        P = exp(x) - a*y*x**level
        Qval = cos(y) + b*x*y**level
        return r*(Qval*cos(t) - P*sin(t))

    _check(float(coefficient)*pi, _integral(direct, 0, s*2*pi, 256))
    answer = f"偏导之差为 {curl}，曲线积分为 ({coefficient})π。"
    steps = [(4, f"exp(x) 对 y 的偏导和 cos y 对 x 的偏导都为零，故差为 {curl}。"),
             (3, f"P、Q 在圆盘及边界上连续可微，按格林公式转为圆盘上的二重积分。逆时针取正，"
              f"本题方向因子为 {s}。"), (5, detail + f"计入方向后得 ({coefficient})π。")]
    return _long("曲线积分", question, answer, steps)


def _optimize(rng, level):
    m, n = (1, 1) if level == 0 else (2, 1) if level == 1 else (2, 3)
    a, b = rng.randint(2, 4), rng.randint(2, 4)
    scale = rng.randint(2, 5)
    T = (m+n+1)*scale
    x, y = Q(m*scale, a), Q(n*scale, b)
    value = x**m * y**n * scale
    form = f"{_power('x', m)} · {_power('y', n)}({T} − {a}x − {b}y)"
    question = (f"设 x ≥ 0，y ≥ 0，{a}x + {b}y ≤ {T}，函数 f(x,y) = {form}。"
                "\n（1）求区域内部全部驻点。（7 分）\n（2）求全局最大值并说明理由。（5 分）")
    answer = f"唯一内点驻点为 ({x}, {y})，最大值为 {value}。"
    steps = [(3, f"设 z = {T} − {a}x − {b}y。内点处 f > 0。令 ln f 的两个偏导为零，"
              f"得 {m}/x = {a}/z，{n}/y = {b}/z。"),
             (4, f"代入约束得 {m+n+1}z = {T}，故 z = {scale}，驻点为 ({x}, {y})。"),
             (3, "区域闭且有界，函数连续，最大值能取到。三条边上均为零，内点为正，最大点必在内部。"),
             (2, f"内点驻点唯一，代入得最大值 {value}。")]
    # 独立核算：对 ax/m、by/n 各重复 m、n 次，再与 z 一起用算术几何平均不等式。
    _check(a*x + b*y + scale, T)
    _check(value, Q(T, m+n+1)**(m+n+1) * Q(m, a)**m * Q(n, b)**n)
    return _long("多元函数最值", question, answer, steps)


def _cos_moments(rng, level):
    a = rng.randint(2, 5)
    intro = f"设 Jₙ = ∫ cosⁿ({a}x) dx，积分下限为 0，上限为 π/{2*a}，n 为非负整数。"
    recurrence = "证明当 n ≥ 2 时，nJₙ = (n − 1)Jₙ₋₂。"
    derivation = (f"令 t = {a}x，得 Jₙ = (1/{a})∫ cosⁿ t dt，t 从 0 到 π/2。"
                  "将一个 cos t 与 dt 合并为 d(sin t)，分部积分，端点项为零。")
    relation = "用 sin² t = 1 − cos² t 得 Jₙ = (n − 1)(Jₙ₋₂ − Jₙ)，移项即得递推式。"
    steps = [(2, derivation), (2, relation)]
    question = intro + f"\n（1）{recurrence}（4 分）"
    n = rng.choice((5, 7, 9, 11))
    value = Q(1, a)
    for j in range(3, n+1, 2):
        value *= Q(j-1, j)
    _check(value, _integral(lambda x: cos(a*x)**n, 0, pi/(2*a)))
    if not level:
        question += f"\n（2）求 J₀、J₁ 以及 J{_sub(n)}。（8 分）"
        answer = f"递推式成立。J₀ = π/{2*a}，J₁ = 1/{a}，J{_sub(n)} = {value}。"
        factors = " × ".join(f"({j-1}/{j})" for j in range(n, 1, -2))
        steps.extend([(3, f"分别积常数 1 和 cos({a}x)，得 J₀ = π/{2*a}，J₁ = 1/{a}。"),
                      (5, f"从 n = {n} 开始每次降两次幂，J{_sub(n)} = {factors} × J₁ = {value}。")])
    elif level == 1:
        question += "\n（2）证明 nJₙJₙ₋₁ 与正整数 n 无关，并求 nJₙ² 在 n 趋于无穷时的极限。（8 分）"
        answer = f"递推式成立。恒量与极限均为 π/{2*a*a}。"
        steps.extend([(3, f"递推式乘以 Jₙ₋₁，得 nJₙJₙ₋₁ = (n − 1)Jₙ₋₁Jₙ₋₂。"
                       f"逐步降至 J₁J₀ = π/{2*a*a}。"),
                      (3, "积分区间上余弦在 0 与 1 之间，故 Jₙ₊₁ ≤ Jₙ ≤ Jₙ₋₁。"
                       "再用递推式得 n/(n + 1) ≤ Jₙ/Jₙ₋₁ ≤ 1。"),
                      (2, f"由夹逼，比值趋于 1。把恒量乘以此比值得 nJₙ²，极限为 π/{2*a*a}。")])
    else:
        k = rng.choice((3, 5, 7))
        idx = "Jₙ₊" + _sub(k)
        question += (f"\n（2）求 n 趋于无穷时 n(1 − {idx}/Jₙ) 的极限。（8 分）")
        answer = f"递推式成立。所求极限为 {k}/2。"
        steps.extend([(3, f"记 z = cos({a}x)。由 (1 − z)² ≤ (1 − z²)² 得"
                       " 0 ≤ Jₙ − 2Jₙ₊₁ + Jₙ₊₂ ≤ Jₙ − 2Jₙ₊₂ + Jₙ₊₄。"
                       "由递推式，最右端等于 3Jₙ/[(n + 2)(n + 4)]。"),
                      (3, "两端同乘 n/Jₙ，故中项趋于零。又 n(1 − Jₙ₊₂/Jₙ) = n/(n + 2) 趋于 1。"
                       "两式相加得 2n(1 − Jₙ₊₁/Jₙ) 趋于 1。"),
                      (2, f"把 Jₙ − {idx} 拆成 {k} 个相邻差。对任一固定非负整数 j，因相邻比趋于 1，"
                       "从 Jₙ 起相隔 j 项的两项之比也趋于 1。又 n/(n+j) 趋于 1，故每个差乘以 n/Jₙ 后均趋于 1/2，求和得 "
                       f"{k}/2。")])
    if level:
        # 用 t = √n · ax 直接数值积分，log1p 与 expm1 避免主项相减损失。
        size = 10**9

        def scaled_log(t):
            return log1p(-2*sin(t/(2*size**0.5))**2)

        norm = _integral(lambda t: exp(size*scaled_log(t)), 0, 12, 512)
        if level == 1:
            _check(pi/(2*a*a), (norm/a)**2)
        else:
            gap = _integral(lambda t: -expm1(k*scaled_log(t))*exp(size*scaled_log(t)), 0, 12, 512)
            _check(Q(k, 2), size*gap/norm)
    return _long("积分递推与极限", question, answer, steps)


def _recurrence(rng, level):
    a = rng.randint(2, 5)
    first = f"设 Iₙ = ∫₀¹ xⁿ/(1 + {a}x) dx，n 为非负整数。"
    recurrence = f"对 n ≥ 1，验证 Iₙ₋₁ + {a}Iₙ = 1/n。"
    identity = f"合并被积函数，分子化为 xⁿ⁻¹(1 + {a}x)，约分积分得 1/n。"
    gap = f"Iₙ − 1/[{a+1}(n + 1)]"
    diff = (f"记差为 Eₙ。通分得 Eₙ = ({a}/{a+1})∫₀¹ xⁿ(1 − x)/(1 + {a}x) dx。")
    bound = f"由分母不小于 1，得 0 ≤ Eₙ ≤ {a}/[{a+1}(n + 1)(n + 2)]。"
    if not level:
        question = first + f"\n（1）{recurrence}（5 分）\n（2）求 I₀ 和 I₁。（7 分）"
        answer = f"递推式成立，I₀ = ln({a+1})/{a}，I₁ = 1/{a} − ln({a+1})/{a*a}。"
        steps = [(5, identity), (4, f"以 t = 1 + {a}x 换元，得 I₀ = ln({a+1})/{a}。"),
                 (3, f"令 n = 1，I₁ = (1 − I₀)/{a}，代入化简得结果。")]
        _check((1-log1p(a)/a)/a, _integral(lambda x: x/(1+a*x), n=512))
    elif level == 1:
        question = first + f"\n（1）{recurrence}（4 分）\n（2）求 nIₙ 在 n 趋于无穷时的极限。（8 分）"
        answer = f"递推式成立，极限为 1/{a+1}。"
        steps = [(4, identity), (3, f"考察 {gap}。" + diff), (3, bound),
                 (2, f"所以 nEₙ 趋于零，nIₙ 与 n/[{a+1}(n + 1)] 极限相同。")]
    else:
        question = first + f"\n（1）求 nIₙ 的极限 L。（5 分）\n（2）求 n²[Iₙ − L/(n + 1)] 的极限。（7 分）"
        answer = f"L = 1/{a+1}，第二个极限为 {a}/{(a+1)**2}。"
        steps = [(3, f"考察 {gap}。" + diff), (2, bound + f"故 L = 1/{a+1}。"),
                 (4, f"对 Eₙ 中分母的倒数再减去 1/{a+1}，得 Eₙ = {a}/[{(a+1)**2}(n + 1)(n + 2)] + Rₙ。"
                  f"余项非负且不超过 {a*a}/{(a+1)**2} 乘以 ∫₀¹ xⁿ(1 − x)² dx。"),
                 (3, f"后一个积分等于 2/[(n + 1)(n + 2)(n + 3)]。故 n²Rₙ 趋于零，第二个极限为 {a}/{(a+1)**2}。")]
    if level:
        # x = exp(−t/(n+1)) 将主要贡献移至固定范围，避免 x = 1 处窄峰。
        n = 10**8
        ref = _integral(lambda t: exp(-t)/(1 + a*exp(-t/(n+1))), 0, 40, 4096)
        _check(1/(a+1), n*ref/(n+1))
        if level == 2:
            ref = _integral(lambda t: exp(-t)*(-expm1(-t/(n+1)))/(1+a*exp(-t/(n+1))), 0, 40, 4096)
            _check(a/(a+1)**2, ref*n*n*a/((n+1)*(a+1)))
    return _long("积分递推与极限", question, answer, steps)


def build(seed: int, subject: str, difficulty: str) -> list[dict]:
    """按给定卷种和难度返回已核对的原创高数部分，不含题号和章节字段。"""
    levels = {"basic": 0, "standard": 1, "challenge": 2}
    if subject not in ("math1", "math2") or difficulty not in levels:
        raise ValueError("请选择数学一或数学二和有效难度。")
    math1 = subject == "math1"
    rng, level = Random(seed), levels[difficulty]
    choices = (_limit, _inverse, _symmetry, _mixed)
    choices += (_series, _vector) if math1 else (_roots, _improper, _trig, _tangent)
    questions = [make(rng, level) for make in choices]
    questions += [_upper(rng, level), _minimum(rng, level), _volume(rng, level, math1),
                  _implicit(rng, level)]
    if not math1:
        questions.append(_sequence(rng, level))
    # 独立挑选解法，让同一卷种和种子跨难度对应同一题族，不扰动前面的图示题。
    variants = Random(f"calculus:{subject}:{seed}")
    ode = _first_order if variants.randrange(3) == 0 else _ode
    questions.extend([_bound(rng, level), _region(rng, level), ode(rng, level)])
    if math1:
        curve = variants.choice((_green, _path_integral))
        questions.append(curve(rng, level))
    else:
        moments = variants.choice((_recurrence, _cos_moments))
        questions.extend([_optimize(rng, level), moments(rng, level)])
    _check(len(questions), 14 if math1 else 18)
    _check(sum(q["points"] for q in questions), 96 if math1 else 123)
    return questions
