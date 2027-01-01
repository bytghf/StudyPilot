"""按专题生成可复核的原创练习。无外部请求，先给提示，提交后再展示答案和推导。"""

from __future__ import annotations

import re
import unicodedata
from fractions import Fraction
from random import Random


def _card(title, recognize, condition, reason, steps, pitfall, example):
    return {
        "title": title,
        "recognize": recognize,
        "condition": condition,
        "reason": reason,
        "steps": steps,
        "pitfall": pitfall,
        "example": example,
        "source": "StudyPilot 原创示例 · 按定义推导 · 大纲范围待确认",
    }


def _lesson(title, subject, cards):
    return {
        "title": title,
        "subject": subject,
        "skills": {key: card["title"] for key, card in cards.items()},
        "edges": [(key, "apply") for key in cards if key != "apply"],
        "cards": cards,
    }


LESSONS = {
    "paging": _lesson("二级页表寻址", "408 · 操作系统", {
        "offset": _card(
            "页内偏移位数", "题目给出页大小，要求划分地址低位。",
            "按字节编址，页大小为 2 的整数次幂。",
            "偏移字段有 b 位，就能表示从 0 到 2ᵇ − 1 的全部字节位置。",
            ["把 KiB 乘 1024 化为字节数。", "写成 2 的整数次幂，取指数。", "用最大偏移值加 1 核对页大小。"],
            "若按字编址，先换算每页能容纳的字数。4 KiB 在每字 4 B 的机器上只有 1024 个字。",
            "8 KiB = 8192 B = 2¹³ B，偏移占 13 位，范围为 0 至 8191。",
        ),
        "index": _card(
            "页目录与页表索引", "地址分为页目录号、二级索引和偏移三段。",
            "两级索引从 0 开始，已知二级索引位数，每张二级表等长。",
            "一项页目录对应一整张二级表。虚页号除以每表项数，商选表，余数选项。",
            ["去掉偏移得到虚页号。", "按二级索引位数算每表项数。", "求商与余数，再由商乘每表项数加余数验算。"],
            "二级索引占 10 位时，每表有 1024 项。虚页号 1024 已进入下一张表，索引回到 0。",
            "虚页号 77，每表 16 项。77 = 4 × 16 + 13，故目录号 4，二级索引 13。",
        ),
        "frame": _card(
            "页框与物理地址", "题目给出有效表项中的物理页框号和页内偏移。",
            "表项有效，偏移小于页大小，按字节编址，页与页框等大。",
            "分页只改变页所在位置。页内字节与页框起点的距离保持不变。",
            ["区分页框号与页框起始地址。", "用页框号乘页面字节数求起始地址。", "加上原偏移。"],
            "表项无效或页面不在内存时，无法直接给出当前物理地址。若已给页框起始地址，不再乘页大小。",
            "页大小 1024 B，页框号 7，偏移 42。物理地址为 7 × 1024 + 42 = 7210。",
        ),
        "apply": _card(
            "二级页表寻址", "给虚拟地址和两级映射信息，要得到物理地址。",
            "每个虚页映射到有效页框，题目给全了目标项且没有大页映射。",
            "页目录先选中二级表，其中的目标项再选出页框。",
            ["先用虚拟地址除以页面字节数，保留偏移。", "用虚页号除以二级表项数，分出目录号和索引。", "查两级映射后，用页框号乘页大小再加偏移。"],
            "页目录项给出的二级表所在页框并非数据页框。只查一级就拼接偏移会指向页表自身。",
            "页大小 1 KiB，每表 16 项。虚拟地址 19461 除以 1024 得 19 余 5。目录号 1、索引 3 映射到页框 6，物理地址为 6149。",
        ),
    }),
    "integral": _lesson("定积分与几何面积", "高等数学", {
        "primitive": _card(
            "幂函数原函数", "求单项式的原函数或在区间上的积分。",
            "所练幂次均为非负整数，幂函数在区间上连续。",
            "原函数的导数等于被积函数。指数升 1 后除以新指数，恰好抵消求导时的系数。",
            ["先保留原系数，把指数加 1。", "将系数除以新指数。", "求定积分时用上限值减下限值。"],
            "x⁻¹ 不能套用这个公式，原函数是 ln|x| + C，且区间不能跨过 0。",
            "3x² 的一个原函数是 x³。从 1 到 2 的积分为 8 − 1 = 7。",
        ),
        "sign": _card(
            "区间符号与变号点", "求函数与横轴围成的面积，或题中出现绝对值。",
            "已知函数在给定区间连续，并可判断各段符号。",
            "面积积分在负值段必须取相反数，界点应从零点和区间端点中选取。",
            ["解出区间内的零点。", "在零点两边分别代入一个数判断符号。", "只对负值区间变号。"],
            "零点不一定变号。例如 x² 在原点为零，两侧仍非负。",
            "x − 2 在 [0, 2) 上为负，在 2 处为零，在 (2, 5] 上为正。负值段长度为 2。",
        ),
        "area": _card(
            "带符号积分与几何面积", "已知分段积分值，分别求整个区间的定积分或面积。",
            "上下限从小到大，各小段内函数不变号，合起来覆盖整个区间。",
            "负值段在定积分中减少总量，在几何面积中仍按正面积累加。",
            ["写出各段带符号的积分。", "求定积分时直接相加。", "求面积时分别取绝对值再相加。"],
            "若小段内仍变号，直接取这一段积分的绝对值会抵消部分面积，应继续分段。",
            "两段积分分别为 −3 与 5。定积分为 2，几何面积为 8。",
        ),
        "apply": _card(
            "跨零积分与面积", "幂函数在跨过 0 的区间上同时计算积分与面积。",
            "非零系数、正奇次幂，积分区间左端为负、右端为正。",
            "奇次幂在原点两侧异号，需要分别求出两段的积分贡献。",
            ["标出原点，判断哪一侧在横轴下方。", "求原函数，分别代入左右两段端点。", "先算带符号和，再算各段绝对值之和。"],
            "偶次幂在 0 附近不变号。区间不对称时，即使是奇函数也不能直接判定积分为 0。",
            "x³ 在 [−1, 2] 的两段积分为 −1/4 与 4，总积分 15/4，面积 17/4。",
        ),
    }),
    "arq": _lesson("GBN 与 SR 窗口", "408 · 计算机网络", {
        "space": _card(
            "序号空间", "给定帧编号的位数，或反求至少需要多少位。",
            "所有二进制编码均可用，编号从 0 开始循环。",
            "每一位有两种取值，n 位共有 2ⁿ 种组合。",
            ["分清序号总数和最大序号。", "找出能覆盖所需数量的最小容量，容量只能取 2 的整数次幂。", "前一档容量应小于所需数量。"],
            "若保留某些编码，则可用总数要扣除它们。最大序号 15 对应 16 种编号。",
            "需要 17 个不同序号，4 位只够 16 个，5 位可覆盖 32 个。",
        ),
        "gbn": _card(
            "GBN 发送窗口", "回退 N 帧协议，接收方只按序接收。",
            "接收窗口为 1，采用循环编号，不使用额外轮次标记。",
            "必须留出一个序号以区分新帧和整批确认丢失后的旧帧。",
            ["求可用序号总数。", "减去接收窗口 1。", "核对所需发送窗口不超过该上界。"],
            "如果发送窗口占满 8 个序号，整批确认丢失时再次收到 0 号帧，接收方可能误当作新帧。",
            "4 位编号，GBN 最大发送窗口为 16 − 1 = 15 帧。",
        ),
        "sr": _card(
            "SR 对称窗口", "选择重传协议，发送窗口和接收窗口等大。",
            "序号循环使用，没有额外标记区分轮次，两端窗口相等。",
            "新接收区间不能与可能重传的上一批旧帧序号重叠。",
            ["求序号总数。", "利用两个等大窗口之和不超过序号总数。", "取序号总数的一半作为每端上限。"],
            "若两端窗口不相等，不能直接把每一端都定为一半，应按题设分别检查。",
            "4 位编号，16 个序号，SR 等大的两端窗口各至多 8 帧。",
        ),
        "apply": _card(
            "滑动窗口选择", "同一发送需求要比较 GBN 与 SR 的最少编号位数。",
            "循环编号，全部序号可用，GBN 接收窗口为 1，SR 两端等大。",
            "两种协议的接收窗口不同，所以为防止新旧帧混淆所需的序号总数也不同。",
            ["记发送窗口为 W。", "GBN 至少需要 W + 1 个序号，SR 至少需要 2W 个。", "分别从 2、4、8、16、… 中找出第一个能覆盖需求的值，再取指数。"],
            "当 W 已经是 2 的整数次幂时，GBN 仍要多留一个序号。例如 W = 8 时，两种协议都至少要 4 位。",
            "发送窗口 9 帧时，GBN 需至少 10 个序号，用 4 位。SR 需至少 18 个序号，用 5 位。",
        ),
    }),
}


_STAGES = {"diagnostic", "drill", "variant", "retest"}
_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_SEPARATORS = re.compile(r"\s*[,，、;；]\s*|\s+")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+|[0-9]+/[0-9]+)")
_HEX = re.compile(r"0[xX][0-9a-fA-F]+")


def _power(base: str, exponent: int) -> str:
    return base + str(exponent).translate(_SUPERSCRIPT)


def _question(prompt: str, hint: str, answer, explanation: str, *, address=False):
    values = answer if isinstance(answer, tuple) else (answer,)
    pair = len(values) == 2
    return {
        "prompt": prompt,
        "hint": hint,
        "answer": "，".join(str(x) for x in values),
        "explanation": explanation,
        "format": (
            "按题意依次填两个数，用逗号隔开。" if pair else "填一个数。"
        ) + ("可用十进制或 0x 开头的十六进制。" if address else "可填整数、分数或有限小数。"),
        "address": address,
    }


def _number(value: str, address: bool) -> Fraction:
    if address and _HEX.fullmatch(value):
        return Fraction(int(value, 16))
    if not _NUMBER.fullmatch(value):
        raise ValueError("请按输入提示填写数值，省略单位和计算步骤。")
    try:
        return Fraction(value)
    except ZeroDivisionError:
        raise ValueError("分母不能为零。") from None


def grade(question: dict, answer: str) -> bool:
    """精确核对。无法识别的回答交由界面提示重填，不当成错题。"""
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 160:
        raise ValueError("请填写不超过 160 个字符的数值答案。")
    # 仅接受全角数字和常用标点的等价写法，不把 2³ 误判成十进制 23。
    value = answer.strip().translate(str.maketrans(
        "０１２３４５６７８９．＋－−／，；", "0123456789.+--/,;"
    ))
    fields = _SEPARATORS.split(re.sub(r"\s*/\s*", "/", value))
    expected = question["answer"].split("，")
    if len(fields) != len(expected):
        raise ValueError(question["format"])
    numbers = [_number(word, bool(question.get("address"))) for word in fields]
    return numbers == [Fraction(word) for word in expected]


def recommend_lesson(text: str) -> str | None:
    """只建议专题，不根据提问次数直接判定薄弱点。"""
    line = unicodedata.normalize("NFKC", text).lower()
    groups = {
        "paging": r"页内偏移|页目录|页表|页框|页大小|页面大小|虚页号|虚拟地址|逻辑地址|物理地址|分页寻址",
        "integral": r"(?<!不)定积分|与\s*[横x]\s*轴.*面积|几何面积|积分面积|∫|\\int(?![a-z])|幂函数.*原函数",
        "arq": r"\b(?:gbn|sr|arq)\b|回退\s*n\s*帧|后退\s*n\s*帧|选择重传|滑动窗口|帧序号|序号空间|发送窗口|接收窗口",
    }
    found = [key for key, pattern in groups.items() if re.search(pattern, line, re.ASCII)]
    return found[0] if len(found) == 1 else None


def make_question(lesson: str, skill: str, stage: str, seed: int) -> dict:
    """同一组输入可重现同题。保存题目快照后再供作答，避免历史被模板更新改变。"""
    if lesson not in LESSONS or skill not in LESSONS[lesson]["skills"]:
        raise ValueError("请选择已有专题和知识点。")
    if stage not in _STAGES or type(seed) is not int or seed < 0:
        raise ValueError("练习阶段或题目编号无效。")
    rng = Random(f"{lesson}:{skill}:{stage}:{seed}")
    fn = {"paging": _paging, "integral": _integral, "arq": _arq}[lesson]
    return fn(skill, stage, seed, rng)


def _paging(skill: str, stage: str, seed: int, rng: Random) -> dict:
    drill = stage == "drill"
    retest = stage == "retest"
    shift = rng.choice((10, 11, 12, 13))
    if skill == "offset":
        shift = 10 + (seed + 2) % 11
        size = 1 << shift
        unit = f"{size // 1024} KiB"
        if drill:
            unit = f"{size} B"
        stem = (
            f"一个页框恰好容纳 {size // 4} 个 4 字节的字"
            if retest else f"页面大小为 {unit}"
        )
        return _question(
            f"按字节编址，{stem}。页内偏移占多少位？",
            "先换算一页的字节数，再求需要多少个二进制位才能区分这些字节。",
            shift,
            f"一页有 {size} 字节，{size} = {_power('2', shift)}。"
            f"偏移从 0 到 {size - 1}，恰需 {shift} 位。",
        )

    size = 1 << shift
    if skill == "frame":
        frame = rng.randint(2, 9 if drill else 31)
        offset = rng.randrange(1, 256 if drill else size)
        base = frame * size
        return _question(
            f"按字节编址，页大小 {size} B。有效页表项给出页框号 {frame}。"
            f"页内偏移为 {hex(offset) if retest else offset}，物理地址是多少？",
            "页框号乘一页的字节数，得到页框起点。然后保留原页内偏移。",
            base + offset,
            f"页框起点为 {frame} × {size} = {base}。物理地址为 {base} + {offset} = "
            f"{base + offset}（{hex(base + offset)}）。",
            address=True,
        )

    width = rng.randint(3, 7) if not retest else rng.randint(7, 9)
    count = 1 << width
    directory, index = rng.randint(1, 7), rng.randint(0, count - 1)
    vpn = directory * count + index
    if skill == "index":
        detail = f"每张二级页表有 {count} 项" if drill else f"二级页表索引占 {width} 位"
        return _question(
            f"某二级分页系统中，{detail}，索引从 0 开始。虚页号为 {hex(vpn) if retest else vpn}。"
            "按顺序填页目录号和二级页表索引。",
            "先确定一张二级页表覆盖的虚页数。虚页号已移除页内偏移，求商与余数即可。",
            (directory, index),
            f"每表 {_power('2', width)} = {count} 项。{vpn} = {directory} × {count} + {index}，"
            f"故页目录号为 {directory}，二级索引为 {index}。",
            address=True,
        )

    offset = rng.randrange(1, size)
    va = vpn * size + offset
    alt_dir, alt_index = directory ^ 1, index ^ 1
    frames = rng.sample(range(2, 32), 4)
    rows = list(zip(
        [(directory, index), (alt_dir, index), (directory, alt_index), (alt_dir, alt_index)],
        frames,
    ))
    rng.shuffle(rows)
    mapping = "，".join(f"({d}, {i}) → {f}" for (d, i), f in rows)
    pa = frames[0] * size + offset
    return _question(
        f"按字节编址，页大小 {size // 1024} KiB。从低到高依次为页内偏移、{width} 位二级索引和页目录号。"
        "索引从 0 开始。已知有效映射（页目录号，二级索引）→ 页框号："
        f"{mapping}。虚拟地址 {hex(va) if retest else va} 对应的物理地址是多少？",
        "先把虚拟地址分成虚页号和偏移，再拆虚页号。使用两个索引共同查表。",
        pa,
        f"每页 {size} B。{va} = {vpn} × {size} + {offset}，虚页号为 {vpn}。"
        f"二级表有 {_power('2', width)} = {count} 项。"
        f"再算 {vpn} = {directory} × {count} + {index}，查 ({directory}, {index}) 得页框号 "
        f"{frames[0]}。物理地址为 {frames[0]} × {size} + {offset} = {pa}（{hex(pa)}）。",
        address=True,
    )


def _integral(skill: str, stage: str, seed: int, rng: Random) -> dict:
    drill = stage == "drill"
    retest = stage == "retest"
    if skill == "sign":
        root = rng.randint(-6, 7)
        left, right = rng.sample(range(1, 10), 2)
        increasing = not retest and (drill or seed % 2 == 0)
        slope = rng.randint(1, 6) * (1 if increasing else -1)
        a, b = root - left, root + right
        length = left if increasing else right
        interval = f"[{a}, {root})" if increasing else f"({root}, {b}]"
        constant = -slope * root
        suffix = f" {constant:+d}" if constant else ""
        return _question(
            f"在 [{a}, {b}] 上，直线 y = {slope}x{suffix} 位于横轴下方的区间长度是多少？",
            "先解 y = 0，再根据斜率判断哪一侧为负。",
            length,
            f"令 y = 0 得 x = {root}。斜率为 {slope}，负值区间是 {interval}，长度为 {length}。"
            "零点处函数值恰为 0。",
        )
    if skill == "area":
        lo, hi = rng.sample(range(1, 10 if drill else 31), 2)
        return _question(
            f"连续曲线在左段不高于横轴、右段不低于横轴。两段从左到右的积分分别为 −{lo}、{hi}。"
            + ("两段合起来的定积分是多少？" if retest else "两段与横轴之间的几何面积之和是多少？"),
            "先看要求的是带符号积分还是几何面积。负值段的贡献在这两个量中符号相反。",
            hi - lo if retest else hi + lo,
            f"定积分为 {hi} − {lo} = {hi - lo}。几何面积则为 {hi} + {lo} = {hi + lo}。",
        )

    n = rng.choice((1, 3, 5)) if skill == "apply" else rng.randint(1, 5)
    degree = n + 1
    coefficient = degree * rng.randint(1, 5) if drill else rng.randint(2, 9)
    if retest:
        coefficient = -coefficient
    factor = Fraction(coefficient, degree)
    f = f"{coefficient}x" if n == 1 else _power(f"{coefficient}x", n)
    F = f"({factor}){_power('x', degree)}"
    if skill == "primitive":
        return _question(
            f"已知 F′(x) = {f}，F(0) = 0。把 F(x) 写成 a{_power('x', degree)}，系数 a 是多少？",
            "对所给的 F(x) 求导，再对照同次项的系数。",
            factor,
            f"对 F(x) 求导后系数为 {degree}a，故 {degree}a = {coefficient}，a = {factor}。"
            f"由 F(0) = 0，得 F(x) = {F}。",
        )

    a, b = rng.sample(range(1, 5), 2)
    left, right = -factor * a ** degree, factor * b ** degree
    below = f"[−{a}, 0)" if coefficient > 0 else f"(0, {b}]"
    return _question(
        f"函数 y = {f} 在区间 [−{a}, {b}] 上连续。依次求该区间上的定积分和曲线与横轴之间的几何面积。",
        "原点两侧符号不同。分别算出两段的积分，保留符号求和，再分别取绝对值求和。",
        (left + right, abs(left) + abs(right)),
        f"原函数可取 F(x) = {F}。在 {below} 上函数为负，在零点处等于 0。"
        f"左段积分 F(0) − F(−{a}) = {left}，右段积分 F({b}) − F(0) = {right}。"
        f"故定积分为 {left + right}，几何面积为 |{left}| + |{right}| = {abs(left) + abs(right)}。",
    )


def _arq(skill: str, stage: str, seed: int, rng: Random) -> dict:
    drill = stage == "drill"
    bits = 3 + seed % 10
    size = 1 << bits
    retest = stage == "retest"
    if skill == "space":
        need = rng.randint(5, 129)
        if drill:
            largest = size - 1
            return _question(
                f"序号循环从 0 到 {largest}，两端都包含。共有多少个不同序号？",
                "先列出从 0 到 3 的所有序号，确认是否要把 0 算进去。",
                size,
                f"总数为最大序号减最小序号再加 1，即 {largest} − 0 + 1 = {size}。",
            )
        if retest:
            answer = (need - 1).bit_length()
            return _question(
                f"帧序号从 0 开始，至少区分 {need} 个序号。二进制编号最少用几位？",
                "从 1 位起逐次增加，直到编码容量能覆盖所有序号。",
                answer,
                f"{_power('2', answer - 1)} < {need} ≤ {_power('2', answer)}，故需要 {answer} 位。",
            )
        return _question(
            f"帧序号用 {bits} 位二进制数表示，编码全部可用。不同的序号共有多少个？",
            "每一位都可独立取 0 或 1。注意区分最大序号和序号总数。",
            size,
            f"共 {_power('2', bits)} = {size} 个序号，编号从 0 到 {size - 1}。",
        )
    intro = "帧序号循环使用，全部编码可用，不另设轮次标记。"
    if skill == "apply" or retest:
        window = rng.randint(2, 255) if retest else rng.randint(2, 127)
        gbn = window.bit_length()
        sr = (2 * window - 1).bit_length()
        terms = []
        specs = []
        results = []
        if skill != "sr":
            terms.append("GBN（接收窗口为 1）")
            specs.append(f"GBN 需要 {window} + 1 = {window + 1} 个序号，最少用 {gbn} 位")
            results.append(gbn)
        if skill != "gbn":
            terms.append("SR（两端窗口相等）")
            specs.append(f"SR 需要 2 × {window} = {2 * window} 个序号，最少用 {sr} 位")
            results.append(sr)
        demand = (
            f"需允许在收到首个确认前连续发送 {window} 帧" if retest
            else f"发送窗口为 {window} 帧"
        )
        return _question(
            f"{intro}{demand}。按题中顺序写出 {'和'.join(terms)} 所需的最少编号位数。",
            "两个窗口之和不能大于可用序号总数。先求所需数量，再从小到大试编号位数，直到容量足够。",
            tuple(results),
            "。".join(specs) + "。",
        )
    given = f"可用序号共 {size} 个" if drill else f"编号占 {bits} 位"
    if skill == "gbn":
        return _question(
            f"{intro}GBN 协议接收窗口为 1 帧，{given}。发送窗口最大是多少帧？",
            "考虑一整批确认丢失的情况，必须为接收窗口留出序号。",
            size - 1,
            f"共有 {size} 个序号。发送窗口最大为 {size} − 1 = {size - 1} 帧。",
        )
    return _question(
        f"{intro}SR 协议中两端窗口大小相同，{given}。每端窗口最大是多少帧？",
        "发送与接收窗口相等，两个窗口之和不能超过序号空间。",
        size // 2,
        f"共有 {size} 个序号，两端等大，每端窗口最大为 {size} ÷ 2 = {size // 2} 帧。",
    )
