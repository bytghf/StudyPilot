"""数学一、二线性代数原创题。以有理数行列式、回代和正交条件复核答案。"""

from fractions import Fraction as F
from itertools import combinations, permutations
from random import Random


def _require(ok):
    if not ok:
        raise ValueError("线性代数题未通过独立验算。")


def _vec(values):
    return "(" + ", ".join(map(str, values)) + ")"


def _matrix(a):
    return "，".join(map(_vec, a))


def _dot(x, y):
    return sum(u * v for u, v in zip(x, y))


def _mv(a, x):
    return [_dot(row, x) for row in a]


def _det(a):
    # 本模块只使用二阶和三阶矩阵。按排列展开，不依赖题解中的行变换。
    total = 0
    for p in permutations(range(len(a))):
        prod = (-1) ** sum(p[i] > p[j] for i, j in combinations(range(len(a)), 2))
        for i, j in enumerate(p):
            prod *= a[i][j]
        total += prod
    return total


def _add_scalar(a, k):
    return [[x + k * (i == j) for j, x in enumerate(row)] for i, row in enumerate(a)]


def _check_factor(label, transform, target):
    def judge(z):
        actual = transform(F(z))
        return actual == target, f"{label}为 {actual}" + ("" if actual == target else f"，应为 {target}")

    return judge


def _choice(rng, topic, stem, key, distractors, explanation, judge):
    values = []
    for candidate in [key, *distractors, -key, key + 1, key - 1, key + 2]:
        if candidate not in values:
            values.append(candidate)
        if len(values) == 4:
            break
    _require(len(values) == 4)
    rng.shuffle(values)
    rows = []
    for letter, value in zip("ABCD", values):
        ok, reason = judge(value)
        _require(ok == (value == key))
        rows.append(f"{letter}. {value}")
        explanation += f"\n{letter}. {'正确' if ok else '错误'}（{value}）。{reason}。"
    return dict(kind="选择题", points=5, topic=topic, question="\n".join([stem, *rows]),
                answer="ABCD"[values.index(key)], explanation=explanation)


def _det_question(rng, level, branch):
    if branch:
        u, v = (rng.sample(range(1, 6), 3) for _ in range(2))
        product = _dot(u, v)
        p = [1, 1, rng.choice((2, 3))][level]
        a = _add_scalar([[x * y for y in v] for x in u], p)
        stem = (f"三维列向量 u = {_vec(u)}^T，v = {_vec(v)}^T，I 为三阶单位矩阵。"
                f"令 A = {p if p > 1 else ''}I + uv^T。")
        detail = f"v^T u = {product}。沿 u 的特征值为 {p + product}，与 v 垂直的平面上特征值为 {p}。"
        if level == 0:
            stem += "求行列式 |A|。"
            key = product + 1
            detail += f"特征值相乘得 {key}。"
            _require(_det(a) == key)
            judge = _check_factor("|A| − |I| 的值", lambda z: z-1, product)
        elif level == 1:
            stem += "若 A 的逆矩阵乘以 u 等于 ku，则 k 为多少？"
            key = F(1, product + 1)
            detail += f"A 可逆，由 A(ku) = u 得 k = {key}。"
            _require(_det(a) and _mv(a, [v * key for v in u]) == u)
            judge = _check_factor("A(ku) 中 u 的系数", lambda z: z*(1+product), 1)
        else:
            stem += "求 |2I - A^(-1)|。"
            key = (2 - F(1, p)) ** 2 * (2 - F(1, p + product))
            detail += f"将各特征值 λ 代入 2 - 1/λ 后相乘，得 {key}。"
            twice = [[2 * x for x in row] for row in a]
            _require(key * _det(a) == _det(_add_scalar(twice, -1)))
            judge = _check_factor("乘回 |A| 后的 |2A − I|", lambda z: z*_det(a),
                                  _det(_add_scalar(twice, -1)))
        return _choice(rng, "秩一修正", stem, key, [1 / F(key), product, 1 - product, -key], detail, judge)

    a, b, c = rng.sample(range(2, 9), 3)
    d = rng.randint(2, 7)
    k = rng.choice((2, 3, 4))
    det = a * d + b * c
    if level == 0:
        m = [[a, b], [-c, d]]
        key = det
        stem = f"二阶矩阵 A 的两行分别为 {_matrix(m)}。求 |A|。"
        detail = f"主对角线元素乘积减去副对角线元素乘积，得 {a} × {d} + {b} × {c} = {key}。"
        _require(_det(m) == key)
        judge = _check_factor("扣除主对角线乘积后余量", lambda z: z-a*d, b*c)
    else:
        m = [[a, b, 1], [-c, d, 2], [0, 0, 1]]
        stem = f"三阶矩阵 A 的各行依次为 {_matrix(m)}。"
        detail = f"按末行展开得 |A| = {a} × {d} + {b} × {c} = {det}。"
        if level == 1:
            stem += f"交换前两行，再把新的第一行乘以 {k}，最后将第三行加到第二行，得到 B。求 |B|。"
            key = -k * det
            detail += f"交换两行变号，倍乘一行引入因子 {k}，行相加不改变行列式，故 |B| = {key}。"
            _require(_det([[k * x for x in m[1]], [a, b, 2], m[2]]) == key)
            judge = _check_factor("逆变换还原的 |A|", lambda z: -z/k, det)
        else:
            stem += "记 A 的伴随矩阵为 B。求 |B + A^(-1)|。"
            key = F((det + 1) ** 3, det)
            detail += f"B = |A| A^(-1)，提取公因子得 (|A| + 1)^3 / |A| = {key}。"
            inv = [[F(d, det), F(-b, det), F(2 * b - d, det)],
                   [F(c, det), F(a, det), F(-c - 2 * a, det)], [0, 0, 1]]
            adj = [[d, -b, 2 * b - d], [c, a, -c - 2 * a], [0, 0, det]]
            _require(_det([[x + y for x, y in zip(r, s)] for r, s in zip(inv, adj)]) == key)
            judge = _check_factor("乘回 |A| 后的值", lambda z: z*det, (det+1)**3)
    return _choice(rng, "行列式性质", stem, key, [-key, a * d - b * c, det ** 2, det], detail, judge)


def _quadratic(rng, level, branch):
    a, b = rng.randint(2, 6), rng.randint(1, 4)
    if branch:
        n = 3 if level == 2 else 2
        extra = [rng.randint(-6, -1)] if n == 3 else []
        spectrum = [a + b, a - b, *extra]
        m = [[a, b], [b, a]] if n == 2 else [[a, b, 0], [b, a, 0], [0, 0, extra[0]]]
        stem = f"实对称矩阵 A 的各行依次为 {_matrix(m)}。"
        detail = f"前两维的和、差方向分别给出特征值 {a + b} 和 {a - b}。"
        if not level:
            key, test = max(spectrum), m
            stem += "求 A 的最大特征值。"
        else:
            k = rng.randint(2, 7)
            vals = [v * (v - k) for v in spectrum]
            key = max(vals)
            test = [[_dot(r, s) - k * m[i][j] for j, s in enumerate(m)] for i, r in enumerate(m)]
            if level == 1:
                stem += f"求 A² - {k}A 的最大特征值。"
            else:
                stem += f"对所有满足 x^T x = 1 的实列向量 x，求 x^T (A² - {k}A)x 的最大值。"
                detail += f"第三个特征值为 {extra[0]}，单位向量上二次型的最大值等于矩阵的最大特征值。"
            detail += f"将原特征值逐一代入 λ² - {k}λ，得到 {_vec(vals)}。"
        # 最大特征值的独立判据是 λI - B 半正定且奇异。
        z = _add_scalar([[-x for x in r] for r in test], key)
        _require(_det(z) == 0 and all(
            _det([[z[i][j] for j in part] for i in part]) >= 0
            for length in range(1, n) for part in combinations(range(n), length)
        ))

        def largest(option):
            eigenvalues = vals if level else spectrum
            if option not in eigenvalues:
                if level == 2:
                    if option > key:
                        return False, f"超过特征值的加权平均上界 {key}"
                    return False, f"沿最大特征值的单位特征向量可再增大 {key-option}"
                shifted = _add_scalar([[-x for x in row] for row in test], option)
                return False, f"代入特征行列式得 {_det(shifted)}，非零"
            if option < key:
                return False, f"虽是特征值，但比另一特征值 {key} 小"
            return True, "它在谱中最大，对应单位特征向量可达此值"

        return _choice(rng, "对称矩阵的谱", stem, key, [a - b, a, 2 * a, -key],
                       detail + f"最大值为 {key}。", largest)

    c, d = rng.randint(2, 5), rng.randint(2, 7)
    if not level:
        form = f"x² + {2 * a}xy + ty²"
        bound = a ** 2
        steps = f"配成 (x + {a}y)² + (t - {a ** 2})y²"
        def matrix(t):
            return [[1, a], [a, t]]
    else:
        b = b if level == 2 else 0
        xz = f" + {2 * b}xz" if b else ""
        form = f"x² + {2 * a}xy{xz} + {a*a + c}y² + {2*(a*b + d)}yz + tz²"
        bound = b ** 2 + F(d ** 2, c)
        tail = f" + {b}z" if b else ""
        steps = f"依次配方，得 (x + {a}y{tail})² + {c}(y + ({d}/{c})z)² + (t - {bound})z²"
        def matrix(t):
            return [[1, a, b], [a, a*a + c, a*b + d], [b, a*b + d, t]]

    key = int(bound) + 1
    for t in (key - 1, key):
        m = matrix(t)
        positive = all(_det([row[:n] for row in m[:n]]) > 0 for n in range(1, len(m) + 1))
        _require(positive == (t == key))

    def smallest(option):
        final = _det(matrix(option))
        if final <= 0:
            return False, f"矩阵行列式为 {final}，未满足严格正定"
        if _det(matrix(option-1)) > 0:
            return False, f"减一后 t = {option-1} 仍正定，故不是最小值"
        return True, f"末项系数为 {option-bound}，减一后不再为正"

    return _choice(rng, "二次型正定性", f"使实二次型 {form} 正定的最小整数 t 是多少？",
                   key, [key - 1, key + 1, key - 2],
                   f"{steps}。必须有 t > {bound}，故最小整数为 {key}。", smallest)


def _blank(rng, level, branch):
    if branch:
        a, b, c = rng.sample(range(1, 7), 3)
        u, v, w = [1, a, 0], [b, 1, c], [0, 1, 1]
        stem = f"在三维欧氏空间中，u = {_vec(u)}，v = {_vec(v)}。"
        uv = b + a
        if not level:
            key = uv
            stem += "求 u 与 v 的内积。"
            detail = f"对应坐标相乘再相加，得 {b} + {a} = {uv}。"
            _require(_dot(u, v) == key)
        elif level == 1:
            key = F(uv, 1 + a*a)
            stem += "若 v 在 u 所在直线上的正交投影为 ku，求 k。"
            detail = f"k 为内积与 u 的模长平方之比，即 {uv}/{1+a*a} = {key}。"
            _require(_dot([x-key*y for x, y in zip(v, u)], u) == 0)
        else:
            normal = [a, -1, 1]
            key = F((a*b - 1 + c) ** 2, a*a + 2)
            stem += f"令 w = {_vec(w)}，求 v 到 u 与 w 所张成平面的距离平方。"
            detail = (f"可取法向量 n = {_vec(normal)}。距离平方为内积 (v·n) 的平方除以 n·n，"
                      f"得 {a*b - 1 + c}²/{a*a+2} = {key}。")
            _require(_det([u, w, v]) ** 2 == key * (_dot(u, u)*_dot(w, w) - _dot(u, w) ** 2))
        topic = "向量内积与投影"
    else:
        a, b, c = rng.sample(range(2, 9), 3)
        d, p, q = rng.sample(range(1, 8), 3)
        if level == 0:
            key = b * p
            stem = f"关于 x、y 的方程组 x + {a}y = {p}，{b}x + {a*b}y = t 有解，求 t。"
            detail = f"第二式左端为第一式左端的 {b} 倍，故 t = {key}。"
            _require(_det([[1, p], [b, key]]) == 0)
        else:
            key = b*p + c*q
            stem = (f"已知关于 x、y、z 的方程组前两式为 x + {a}y = {p}，y + {d}z = {q}，"
                    f"第三式为 {b}x + {a*b+c}y + {c*d}z = ")
            rhs = [[1, a, p], [0, 1, q], [b, a*b + c, key]]
            if level == 1:
                stem += "t。若方程组有解，求 t。"
                detail = f"第三式左端是前两式左端的 {b} 倍与 {c} 倍之和，t = {key}。"
                _require(_det(rhs) == 0)
            else:
                stem = stem.replace(f"= {p}，", "= t，") + "t²。求使方程组有解的所有实数 t 的平方和。"
                key = b*b + 2*c*q
                detail = (f"第三式左端是前两式左端的 {b} 倍与 {c} 倍之和，故 t² = {b}t + {c*q}。"
                          f"方程有两个异号实根，根之和为 {b}，积为 -{c*q}，平方和为 {key}。")
                # 由增广矩阵子式在三个点的取值重建二次多项式。
                lo, mid, hi = [_det([[1, a, t], [0, 1, q], [b, a*b+c, t*t]]) for t in (-1, 0, 1)]
                _require(lo + hi - 2*mid == 2 and (hi-lo)**2 - 8*mid == 4*key)
        topic = "向量组与相容性"
    return dict(kind="填空题", points=5, topic=topic, question=stem, answer=str(key), explanation=detail)


def _system(rng, level):
    a, b, c = rng.sample(range(2, 6), 3)
    p, q = rng.randint(2, 5), rng.randint(1, 4)
    d, e = rng.randint(2, 7), rng.randint(2, 6)
    n, root, last = p*a + q, p*b + q*c, p*d + q*e
    row1, row2 = [1, a, b, d], [0, 1, c, e]
    if level == 2:
        row1 = [x + y for x, y in zip(row1, row2)]
    anchor, v = [d-a*e, e, 0], [a*c-b, -c, 1]
    weights = [1, 1, 1] if level < 2 else [1, 2, 3]
    weighted = [m*x for m, x in zip(weights, v)]
    t = 2 if not level else -F(_dot(anchor, weighted), _dot(v, weighted))
    sol = [x + t*y for x, y in zip(anchor, v)]
    if not level:
        query = "在上述无穷多解中求 z = 2 的解。"
        why = "令自由参数为 2，代入通解"
    else:
        expr = "x² + y² + z²" if level == 1 else "x² + 2y² + 3z²"
        query = f"在上述无穷多解中求使 {expr} 最小的解。"
        why = (f"代入目标式，关于 r 的二次项系数为 {_dot(v, weighted)}，"
               f"一次项系数为 {2 * _dot(anchor, weighted)}，故在 r = {t} 时取唯一最小值")
    mat = [row1[:3], row2[:3], [p, n, root]]
    rhs = [row1[3], e, last]
    _require(_det(mat) == 0 and _det([row1[:2], row2[:2]]) == 1)
    mat[2][2] += 1
    _require(_det(mat) == 1 and _mv(mat, anchor) == rhs)
    mat[2][2] -= 1
    _require(_mv(mat, v) == [0, 0, 0] and _mv(mat, sol) == rhs)
    _require(_dot(weighted, sol) == 0 if level else sol[2] == 2)
    restore = "先将第一式减去第二式。" if level == 2 else ""
    return dict(
        kind="解答题", points=12, topic="参数方程组与解空间",
        question=(
            f"设 t 为实数，考虑实数域上的线性方程组\n"
            f"x + {row1[1]}y + {row1[2]}z = {row1[3]}，\ny + {c}z = {e}，\n"
            f"{p}x + {n}y + tz = {last}。\n"
            "（1）求使方程组有无穷多解的 t，并说明此时系数矩阵的秩。（4 分）\n"
            "（2）在该 t 下求通解和对应齐次方程组的一个基础解系。（4 分）\n"
            f"（3）{query}（4 分）"
        ),
        answer=(f"（1）t = {root}，秩为 2。\n（2）通解为 {_vec(anchor)} + r{_vec(v)}，r 为实数，"
                f"基础解系仅含向量 {_vec(v)}。\n（3）{_vec(sol)}。"),
        explanation=(
            f"（1）{restore}第三式减去当前第一式的 {p} 倍与第二式的 {q} 倍，得到 (t - {root})z = 0。"
            f"前两式独立，所以 t = {root} 时秩为 2 且有无穷多解，否则有唯一解。\n"
            f"（2）令 z = r，回代得 y = {e} - {c}r，x = {d} - {a}y - {b}r。"
            f"常数部分为 {_vec(anchor)}，r 的系数向量 {_vec(v)} 为零空间的一组基。\n"
            f"（3）{why}，得 {_vec(sol)}。\n评分参考　消元与秩各 2 分，通解与基础解系各 2 分，"
            "确定参数和写出最终解各 2 分。"
        ),
    )


def _symmetric(rng, level):
    a, k = rng.randint(1, 4), rng.choice((2, 3, -2))
    u = [1, rng.choice((-2, 1, 2))]
    if level:
        u.append(rng.choice((-1, 1, 2)))
    n = len(u)
    w = rng.sample(range(1, 8), n)
    if not _dot(w, u) or w[1] == u[1]*w[0]:
        w[0] += 10
    size = _dot(u, u)
    root = a + k * size
    mat = _add_scalar([[k*x*y for y in u] for x in u], a)
    factor = F(_dot(u, w), size)
    parallel = [factor*x for x in u]
    other = [x-y for x, y in zip(w, parallel)]
    shift = rng.randint(2, 6)
    if level == 2:
        query = f"解方程 (A² + {shift}I)x = w。"
        f, g = F(1, root*root + shift), F(1, a*a + shift)
        step = (f"两个子空间上 A² + {shift}I 的特征值都是正数，故可逆。"
                f"将两个分量分别乘以 {f}、{g}")
    else:
        power = 2 if not level else 4
        query = f"求 A^{power} w。"
        f, g = root ** power, a ** power
        step = f"两个分量分别乘以对应特征值的 {power} 次方，即 {f}、{g}"
    value = [f*x + g*y for x, y in zip(parallel, other)]
    _require(_mv(mat, u) == [root*x for x in u] and _mv(mat, other) == [a*x for x in other])
    for i in range(1, n):
        probe = [-u[i]] + [int(j == i) for j in range(1, n)]
        _require(_mv(mat, probe) == [a*x for x in probe])
    if level == 2:
        _require([x + shift*y for x, y in zip(_mv(mat, _mv(mat, value)), value)] == w)
    else:
        check = w
        for _ in range(power):
            check = _mv(mat, check)
        _require(check == value)
    return dict(
        kind="解答题", points=12, topic="实对称矩阵与正交分解",
        question=(
            f"实对称矩阵 A 的各行依次为 {_matrix(mat)}，给定列向量 w = {_vec(w)}^T，I 为单位矩阵。\n"
            f"（1）求 A - {a}I 的秩及 A 的全部特征值，注明重数。（4 分）\n"
            f"（2）将 w 分解成对应于非 {a} 特征值的分量和对应于 {a} 的分量。（4 分）\n"
            f"（3）{query}（4 分）"
        ),
        answer=(
            f"（1）秩为 1，{root} 为单根，{a} 的重数为 {n-1}。\n"
            f"（2）两分量依次为 {_vec(parallel)}^T 和 {_vec(other)}^T。\n（3）{_vec(value)}^T。"
        ),
        explanation=(
            f"（1）令 u = {_vec(u)}^T，可验证 A - {a}I = {k}uu^T，秩为 1。"
            f"沿 u 的特征值为 {a} + ({k}) × {size} = {root}，正交补上为 {a}。\n"
            f"（2）投影系数为 (u^T w)/(u^T u) = {factor}，得到 {_vec(parallel)}^T。"
            f"用 w 减去该投影得 {_vec(other)}^T。\n"
            f"（3）{step}，相加得 {_vec(value)}^T。\n"
            "评分参考　秩与特征值各 2 分，两分量各 2 分，分量变换与求和各 2 分。"
        ),
    )


def build(seed: int, subject: str, difficulty: str) -> list[dict]:
    if type(seed) is not int or seed < 0 or subject not in ("math1", "math2"):
        raise ValueError("线性代数仅支持数学一、数学二，试卷序号应为非负整数。")
    levels = ("basic", "standard", "challenge")
    if difficulty not in levels:
        raise ValueError("请选择基础、标准或挑战难度。")
    level = levels.index(difficulty)
    rng = Random(f"algebra:1:{seed}:{subject}:{difficulty}")
    return [
        _det_question(rng, level, seed % 2),
        _quadratic(rng, level, seed // 2 % 2),
        _blank(rng, level, seed // 4 % 2),
        _system(rng, level) if seed % 2 else _symmetric(rng, level),
    ]
