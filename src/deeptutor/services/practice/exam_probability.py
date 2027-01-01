"""数学一概率统计原创题。用有理数、有限状态枚举与矩校验数值。"""

from fractions import Fraction as F
from itertools import product
from math import comb
from random import Random


def _require(ok):
    if not ok:
        raise ValueError("概率统计题未通过独立验算。")


def _event_check(favorable, possible, label, hints):
    # 候选概率与条件样本空间大小相乘，须恰好还原有利权重。
    def judge(value):
        actual = possible*value
        if actual == favorable:
            return True, f"乘以 {possible}，恰得{label} {favorable}"
        reason = hints.get(value, f"乘以 {possible} 得 {actual}，{label}应为 {favorable}")
        return False, reason

    return judge


def _choice(rng, topic, stem, key, alternatives, detail, judge, probability=False):
    pool = []
    for v in [key, *alternatives, key / 2, key / 3, 2 * key / 3, *map(F, range(1, 6))]:
        if v not in pool and (not probability or 0 <= v <= 1):
            pool.append(v)
        if len(pool) == 4:
            break
    _require(len(pool) == 4 and key in pool)
    rng.shuffle(pool)
    options = []
    for letter, value in zip("ABCD", pool):
        ok, reason = judge(value)
        _require(ok == (value == key))
        options.append(f"{letter}. {value}")
        detail += f"\n{letter}. {'正确' if ok else '错误'}（{value}）。{reason}。"
    return dict(kind="选择题", points=5, topic=topic, question="\n".join([stem, *options]),
                answer="ABCD"[pool.index(key)], explanation=detail)


def _paths(red, black, n):
    """不放回时按每次实际余球数量相乘，与组合计数交叉核对。"""
    for path in product((0, 1), repeat=n):
        remaining, prob = [black, red], F(1)
        for color in path:
            prob *= F(remaining[color], sum(remaining))
            remaining[color] -= 1
        yield path, prob


def _event(rng, level, bayes):
    r, b = rng.randint(4, 7), rng.randint(4, 8)
    if bayes:
        n, target = [(1, 1), (2, 2), (3, 2)][level]
        a = rng.randint(1, 4)
        prior = F(a, 5)
        stem = (f"甲袋有 {r} 个红球和 {b} 个白球，乙袋有 {r-2} 个红球和 {b+2} 个白球。"
                f"以概率 {prior} 选甲袋，否则选乙袋。从所选袋中等可能地不放回抽取 {n} 个球，"
                f"已知恰有 {target} 个红球。所选为甲袋的条件概率是多少？")
        a_ways = comb(r, target) * comb(b, n - target)
        b_ways = comb(r-2, target) * comb(b+2, n-target)
        key = F(a * a_ways, a*a_ways + (5-a)*b_ways)
        detail = (
            f"两袋总球数相同。满足观测的取法数分别为 {a_ways} 和 {b_ways}，"
            f"各自除以总取法数 {comb(r+b, n)} 得似然。由贝叶斯公式，甲袋的后验概率为 "
            f"{a} × {a_ways} / ({a} × {a_ways} + {5-a} × {b_ways}) = {key}。"
        )
        mass = [p * sum(w for path, w in _paths(x, y, n) if sum(path) == target)
                for p, x, y in ((prior, r, b), (1-prior, r-2, b+2))]
        _require(key * sum(mass) == mass[0])
        equal = F(a_ways, a_ways+b_ways)
        judge = _event_check(a*a_ways, a*a_ways+(5-a)*b_ways, "甲袋加权数", {
            equal: "这是两袋等概率入选时的结果，与题给先验不符",
            1-key: "这是观测后来自乙袋的概率",
            prior: "这是甲袋先验概率，观测在两袋的似然不同",
        })
        return _choice(rng, "贝叶斯公式", stem, key, [prior, 1-key, equal], detail, judge, True)

    n = level + 2
    stem = f"袋内有 {r} 个红球和 {b} 个白球。等可能地逐个不放回抽取 {n} 个球。"
    all_ways = comb(r+b, n)
    if level == 0:
        stem += "恰好抽到一个红球的概率是多少？"
        favorable, possible = r*b, all_ways
        detail = f"选一个红球和一个白球，共 {favorable} 种，总取法有 {possible} 种。"
    elif level == 1:
        stem += "已知至少抽到一个红球，恰好抽到两个红球的条件概率是多少？"
        favorable, possible = comb(r, 2)*b, all_ways - comb(b, n)
        detail = f"排除全白后有 {possible} 种取法，其中两红一白有 {favorable} 种。"
    else:
        stem += "已知抽到的红球不少于两个，第一次抽出的球是红球的条件概率是多少？"
        ways = [comb(r, k) * comb(b, n-k) for k in range(2, n+1)]
        favorable = sum(k * count for k, count in enumerate(ways, 2))
        possible = n * sum(ways)
        detail = (f"抽到 2、3、4 个红球的取法数依次为 {ways[0]}、{ways[1]}、{ways[2]}。"
                  "给定有 k 个红球，由位置对称性首球为红的概率为 k/4。对 k 加权平均。")
    key = F(favorable, possible)
    event = [F(), F()]
    for path, mass in _paths(r, b, n):
        if sum(path) >= level:
            good = path[0] == 1 if level == 2 else sum(path) == level + 1
            event[int(good)] += mass
    _require(key * sum(event) == event[1])
    first = F(r, r+b)
    mixed = F(r*b, all_ways)
    contrary = ("两球同色", "恰有一红或三红", "首球为白")[level]
    judge = _event_check(favorable, possible, "有利权重" if level == 2 else "有利取法数", {
        mixed: f"分子只计一红一白，未按 {n} 球的条件样本空间计数",
        first: "这是无附加条件时首球为红的概率",
        1-key: f"这是同一样本空间内补事件“{contrary}”的概率",
    })
    return _choice(rng, "不放回抽样", stem, key, [first, 1-key, mixed],
                   detail + f"所求为 {favorable}/{possible} = {key}。", judge, True)


def _moments(rng, level, indicator):
    if indicator:
        n = rng.randint(6, 11)
        cut = rng.randint(2, n-1)
        stem = (f"随机变量 X 在整数 1 到 {n} 上等可能取值。当 X 不小于 {cut} 时 Y = 1，否则 Y = 0。")
        outcomes = [(F(1, n), x, int(x >= cut)) for x in range(1, n + 1)]
        ex, ey = F(n+1, 2), F(n-cut+1, n)
        vx, vy = F(n*n - 1, 12), ey*(1-ey)
        cov = ey * (F(n+cut, 2) - ex)
        detail = (f"E(X) = {ex}，E(Y) = {ey}。Y = 1 时 X 等可能取 {cut} 至 {n}，"
                  f"所以 E(XY) = {ey} × ({cut}+{n})/2 = {cov + ex*ey}。")
    else:
        a, b, c = [F(v, 7) for v in rng.sample(range(1, 7), 3)]
        stem = (f"相互独立的三个随机变量 U、V、W 只取 0 或 1，取 1 的概率依次为 {a}、{b}、{c}。"
                "记 X = U + V，Y = V + W。")
        outcomes = []
        for u, v, w in product((0, 1), repeat=3):
            prob = (a if u else 1-a) * (b if v else 1-b) * (c if w else 1-c)
            outcomes.append((prob, u+v, v+w))
        ex, ey = a+b, b+c
        cov = b * (1-b)
        vx, vy = a*(1-a)+cov, c*(1-c)+cov
        detail = (f"E(X) = {ex}，E(Y) = {ey}。共同的 V 产生协方差 Var(V) = {cov}，"
                  "其余交叉项的协方差为零。")
    _require(sum(m for m, _, _ in outcomes) == 1)
    if level == 0:
        stem += "求 E(XY)。"
        key = ex * ey + cov
        detail += f"由 E(XY) = E(X)E(Y) + Cov(X,Y)，得 {key}。"
        check = sum(m*x*y for m, x, y in outcomes)
        wrong = [ex*ey, cov, ex+ey]
        labels = [f"仅为两期望的乘积，与乘积期望相差协方差 {cov}",
                  f"这是协方差，还需加上两期望的乘积 {ex*ey}",
                  "这是 E(X + Y)，与 E(XY) 不同"]
    elif level == 1:
        stem += "求 X 与 Y 的协方差。"
        key = cov
        detail += f"利用 Cov(X,Y) = E(XY) - E(X)E(Y)，得 {key}。"
        check = sum(m*(x-ex)*(y-ey) for m, x, y in outcomes)
        wrong = [ex*ey, 0, ex*ey + cov]
        labels = ["这是两期望的乘积，协方差须用乘积期望减去它",
                  f"E(XY) 比 E(X)E(Y) 大 {cov}，两者之差非零",
                  f"这是 E(XY)，还需减去 {ex*ey}"]
    else:
        k = rng.randint(2, 5)
        stem += f"求 X - {k}Y 的方差。"
        key = vx + k*k*vy - 2*k*cov
        detail += (f"Var(X) = {vx}，Var(Y) = {vy}，Cov(X,Y) = {cov}。"
                   f"方差为 {vx} + {k*k} × {vy} - {2*k} × {cov} = {key}。")
        avg = sum(m*(x - k*y) for m, x, y in outcomes)
        check = sum(m*(x - k*y - avg)**2 for m, x, y in outcomes)
        wrong = [vx+k*k*vy, vx+k*k*vy+2*k*cov, vx+k*vy]
        labels = [f"只有方差项，还需减去 {2*k*cov}",
                  f"这是 X + {k}Y 的方差，交叉项符号相反",
                  f"此值为 Var(X) + {k}Var(Y)，Y 的方差系数应为 {k*k} 且须计协方差"]
    _require(check == key)
    hints = dict(zip(wrong, labels))

    def judge(value):
        if value == check:
            if level == 0:
                return True, f"减去 E(X)E(Y) 恰得协方差 {value-ex*ey}"
            if level == 1:
                return True, f"加回 E(X)E(Y) 恰得乘积期望 {value+ex*ey}"
            return True, f"加回均值的平方，恰得二阶原点矩 {value+avg**2}"
        return False, hints.get(value, f"与逐项加权的结果相差 {abs(value-check)}")

    return _choice(rng, "随机变量的数字特征", stem, key, wrong, detail, judge)


def _blank(rng, level, sample):
    if sample:
        n, variance = rng.randint(5, 10), rng.randint(2, 8)
        m = rng.randint(2, n-1)
        stem = f"一列随机变量独立同分布，方差为 {variance}。记 A 为前 {n} 项的算术平均值"
        a = [F(1, n)] * n + [0] * m
        if not level:
            stem += "。求 A 的方差。"
            key = F(variance, n)
            check = sum(v*v for v in a) * variance
            detail = f"{n} 个独立变量的方差相加后再除以 {n}²，得 {key}。"
        elif level == 1:
            stem += f"，B 为前 {m} 项的算术平均值。求 A 与 B 的协方差。"
            key = F(variance, n)
            check = sum(v / m for v in a[:m]) * variance
            detail = f"只有前 {m} 项的同下标配对产生贡献，协方差为 {m} × {variance}/({m} × {n}) = {key}。"
        else:
            stem += f"，B 为第 {m+1} 至第 {m+n} 项的算术平均值。求 A - B 的方差。"
            key = F(2*m*variance, n*n)
            b = [0] * m + [F(1, n)] * n
            check = sum((x-y)**2 for x, y in zip(a, b)) * variance
            detail = f"两个平均值中重合的 {n-m} 项相消，剩余 {2*m} 项独立，故方差为 {key}。"
        topic = "样本均值"
    else:
        n, k = rng.randint(3, 8), rng.choice([2, 3, 4])
        stem = f"从区间 (0, {n}) 上的均匀分布取容量为 {k} 的简单随机样本。"
        if level == 0:
            stem += f"求样本最大值小于 {n-1} 的概率。"
            key = F(n-1, n)**k
            check = 1 - sum(comb(k, i) * F((n-1)**(k-i), n**k) for i in range(1, k+1))
            detail = f"每个观测值小于给定界限的概率为 {n-1}/{n}，由独立性取 {k} 次方，得 {key}。"
        else:
            stem += "求样本最大值" + ("与最小值之差" if level == 2 else "") + "的数学期望。"
            upper, lower = F(n*k, k+1), F(n, k+1)
            key = upper if level == 1 else upper-lower
            check = n - F(n, k+1) * level
            detail = (f"最大值在 (0, {n}) 上的分布函数为 (x/{n})^{k}，求导后乘 x 积分得期望 {upper}。")
            if level == 2:
                detail += f"由对称性最小值期望为 {lower}，两者相减得 {key}。"
        topic = "样本极值"
    _require(key == check)
    return dict(kind="填空题", points=5, topic=topic, question=stem, answer=str(key), explanation=detail)


def _density(rng, level):
    p = (0, rng.randint(1, 2), rng.randint(3, 5))[level]
    ratio = F(rng.randint(1, 4), 5)
    c = (p+1)*(p+2)
    power = lambda k: "" if k == 0 else "x" if k == 1 else f"x^{k}"
    joint = "c" + (" " + power(p) if p else "")
    marginal = f"{p+2} y^{p+1}"
    prob = ratio ** (p+1)
    ex, ey = F(p+1, p+3), F(p+2, p+3)
    xy = F(p+1, p+4)

    # 反向按 y 从 x 到 1 积分，再对 x 从 0 到 1 积分，直接验算混合矩。
    def moment(a, b):
        return F(c, b+1) * (F(1, p+a+1) - F(1, p+a+b+2))

    _require(moment(0, 0) == 1 and moment(1, 0) == ex and moment(0, 1) == ey and moment(1, 1) == xy)
    _require(c * (ratio**(p+1)/(p+1) - ratio**(p+2)/ratio/(p+2)) == prob)
    if level == 0:
        query, key = "求 Y 的数学期望。", f"E(Y) = {ey}"
        step = f"由边缘密度，E(Y) 为 {p+2} y^{p+2} 在 0 至 1 上的积分，得 {ey}。"
    elif level == 1:
        cov = xy - ex*ey
        query, key = "求 X 与 Y 的协方差。", f"Cov(X,Y) = {cov}"
        step = (f"对联合密度分别乘 x、y、xy 后积分，得到 E(X) = {ex}，E(Y) = {ey}，"
                f"E(XY) = {xy}。故 E(XY) - E(X)E(Y) = {cov}。")
    else:
        # Y-X 的尾概率为 (1-t)^(p+2)。
        variance = F(p+2, (p+3)**2*(p+4))
        _require(moment(2, 0)+moment(0, 2)-2*xy-(ey-ex)**2 == variance)
        query, key = "求 Y - X 的分布函数和方差。", (
            f"在 0 < t < 1 上 F(t) = 1 - (1 - t)^{p+2}，"
            f"t ≤ 0 时为 0，t ≥ 1 时为 1。方差为 {variance}"
        )
        step = (f"对 0 < t < 1，先让 y 从 x+t 到 1，再让 x 从 0 到 1-t，"
                f"得 P(Y-X > t) = (1-t)^{p+2}。取补并补全区间外取值。"
                f"由该密度求一、二阶矩，依次为 1/{p+3} 与 2/({p+3} × {p+4})，"
                f"后者减去前者的平方得 {variance}。")
    return dict(
        kind="解答题", points=12, topic="联合密度与条件分布",
        question=(
            f"连续型随机向量 (X,Y) 的联合密度在 0 < x < y < 1 时为 {joint}，其他位置为 0。"
            "其中 c 为正常数。\n（1）求 c 和 Y 的边缘密度。（4 分）\n"
            f"（2）求给定 Y = y 时 X 的条件密度（0 < y < 1）及 P(X < ({ratio})Y)。（4 分）\n"
            f"（3）{query}（4 分）"
        ),
        answer=(f"（1）c = {c}，Y 的密度在 0 < y < 1 时为 {marginal}，其他位置为 0。\n"
                f"（2）在 0 < x < y 时条件密度为 ({p+1}){power(p)} / y^{p+1}，"
                f"其他位置为 0。所求概率为 {prob}。\n（3）{key}。"),
        explanation=(
            f"（1）固定 y，将联合密度对 x 从 0 到 y 积分得 c y^{p+1}/{p+1}。"
            f"再对 y 从 0 到 1 积分得 c/{c} = 1，故 c = {c}，回代即得边缘密度。\n"
            f"（2）联合密度除以边缘密度得到条件密度。对 x 从 0 积分至 ({ratio})y，"
            f"结果为 ({ratio})^{p+1} = {prob}，与 y 无关，再取期望仍为此值。\n"
            f"（3）{step}\n评分参考　归一化与边缘密度各 2 分，条件密度和概率各 2 分，"
            "最后一问列式与计算各 2 分。"
        ),
    )


def _estimate(rng, level):
    k = (1, rng.randint(2, 3), rng.randint(4, 6))[level]
    n = rng.randint(4, 9)
    r = n*k
    factor = F(r+1, r)
    variance = F(1, r*(r+2))
    mean_var = F(1, n*k*(k+2))
    # 由最大值分布的尾函数计算矩，与解答中的密度积分交叉验证。
    def tail(power, order):
        return 1 - F(order, power + order)

    _require(factor*tail(r, 1) == 1 and factor**2*tail(r, 2)-1 == variance)
    _require(((F(k+1, k)**2 * tail(k, 2))-1) / n == mean_var and mean_var > variance)
    if level == 0:
        density = "1/θ"
        query = "求 E(M)，并构造 M 的常数倍作为 θ 的无偏估计量。"
        result = f"E(M) = {F(r, r+1)}θ，无偏估计量为 {factor} M。"
        step = f"用最大值密度乘 m 积分，得 E(M) = {F(r, r+1)}θ，乘以 {factor} 后期望即为 θ。"
    else:
        density = f"{k}x^{k-1} / θ^{k}"
        query = "求常数 a 使 aM 无偏估计 θ，并求 aM 的方差。"
        result = f"a = {factor}，Var(aM) = θ²/{r*(r+2)}。"
        step = (f"由密度求得 E(M) = {F(r, r+1)}θ，E(M²) = {F(r, r+2)}θ²。"
                f"无偏条件给出 a = {factor}。由 a²E(M²) - θ² 得方差 θ²/{r*(r+2)}。")
        if level == 2:
            query += "与样本均值的无偏常数倍相比，哪种估计量的方差更小？请说明。"
            result += f"另一估计量为样本均值的 {F(k+1,k)} 倍，方差 θ²/{n*k*(k+2)}，故 aM 更优。"
            step += (f"由 E(X) = {F(k,k+1)}θ 和 E(X²) = {F(k,k+2)}θ²，样本均值乘以 {F(k+1,k)} 即无偏。"
                     f"由独立性，该估计量方差为 θ²/{n*k*(k+2)}，大于 aM 的方差。")
    return dict(
        kind="解答题", points=12, topic="极大似然与无偏估计",
        question=(
            f"总体 X 的密度在 0 < x ≤ θ 时为 {density}，其他位置为 0，未知参数 θ > 0。"
            f"取容量为 {n} 的简单随机样本，记样本最大值为 M，观测值均为正。\n"
            "（1）写出似然函数，求 θ 的极大似然估计量。（4 分）\n"
            "（2）求 M 的分布函数与概率密度。（4 分）\n"
            f"（3）{query}（4 分）"
        ),
        answer=(
            f"（1）当 θ ≥ M 时，似然为 {k}^{n} 乘各观测值的 {k-1} 次幂之积再除以 θ^{r}，"
            "θ < M 时为 0。极大似然估计量为 M。\n"
            f"（2）在 0 < m < θ 上，分布函数为 (m/θ)^{r}，密度为 {r}m^{r-1}/θ^{r}。"
            "m ≤ 0 时分布函数为 0，m ≥ θ 时为 1，区间外密度取 0。\n"
            f"（3）{result}"
        ),
        explanation=(
            f"（1）独立样本密度相乘，所有样本均落在支撑区间要求 θ ≥ M。"
            f"此时与 θ 有关的因子为 1/θ^{r}，随 θ 严格递减，故取左端点 M。\n"
            f"（2）单个观测不超过 m 的概率在区间内为 (m/θ)^{k}。"
            f"最大值不超过 m 等价于所有观测都不超过 m，取 {n} 次方后对 m 求导得到密度。\n"
            f"（3）{step}\n评分参考　似然函数与极大值各 2 分，分布函数和密度各 2 分，"
            "最后一问矩的计算与结论各 2 分。"
        ),
    )


def build(seed: int, subject: str, difficulty: str) -> list[dict]:
    if type(seed) is not int or seed < 0 or subject != "math1":
        raise ValueError("概率统计仅支持数学一，试卷序号应为非负整数。")
    levels = ("basic", "standard", "challenge")
    if difficulty not in levels:
        raise ValueError("请选择基础、标准或挑战难度。")
    level = levels.index(difficulty)
    rng = Random(f"probability:1:{seed}:{subject}:{difficulty}")
    return [
        _event(rng, level, seed % 2),
        _moments(rng, level, seed // 2 % 2),
        _blank(rng, level, seed // 4 % 2),
        _estimate(rng, level) if seed % 2 else _density(rng, level),
    ]
