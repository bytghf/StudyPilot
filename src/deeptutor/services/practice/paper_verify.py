"""只按原创题面复算数值，不依赖命题器、随机种子、初始答案或判题函数。"""

from fractions import Fraction
import re


def _read(pattern, text):
    match = re.fullmatch(pattern, text, re.ASCII)
    if not match:
        raise ValueError
    return match.groups()


def _shift(byte_count):
    if byte_count <= 0 or byte_count & (byte_count - 1):
        raise ValueError
    return byte_count.bit_length() - 1


def _paging(skill, text):
    if skill == "offset":
        size, = _read(r"按字节编址，页面大小为 (\d{1,4}) KiB。页内偏移占多少位？", text)
        return (_shift(int(size) * 1024),)
    if skill == "index":
        width, page = map(int, _read(
            r"某二级分页系统中，二级页表索引占 ([1-9]) 位，索引从 0 开始。"
            r"虚页号为 (\d{1,6})。按顺序填页目录号和二级页表索引。", text,
        ))
        return page >> width, page & ((1 << width) - 1)
    if skill == "frame":
        size, frame, offset = map(int, _read(
            r"按字节编址，页大小 (\d{1,6}) B。有效页表项给出页框号 (\d{1,4})。"
            r"页内偏移为 (\d{1,6})，物理地址是多少？", text,
        ))
        if offset >= size:
            raise ValueError
        return ((frame << _shift(size)) | offset,)
    if skill != "apply":
        raise ValueError

    size, width, rows, address = _read(
        r"按字节编址，页大小 (\d{1,4}) KiB。从低到高依次为页内偏移、([1-9]) 位二级索引和页目录号。"
        r"索引从 0 开始。已知有效映射（页目录号，二级索引）→ 页框号："
        r"([^。]{1,240})。虚拟地址 (\d{1,12}) 对应的物理地址是多少？", text,
    )
    shift, width, address = _shift(int(size) * 1024), int(width), int(address)
    frames = {}
    for row in rows.split("，"):
        d, i, frame = map(int, _read(r"\((\d{1,4}), (\d{1,4})\) → (\d{1,4})", row))
        if i >= 1 << width or (d, i) in frames:
            raise ValueError
        frames[d, i] = frame
    if len(set(frames.values())) != 4 or len(frames) != 4:
        raise ValueError
    directory = address >> (width + shift)
    index = (address >> shift) & ((1 << width) - 1)
    offset = address & ((1 << shift) - 1)
    return ((frames[directory, index] << shift) | offset,)


_DEGREE = {"": 1, "²": 2, "³": 3, "⁴": 4, "⁵": 5, "⁶": 6}


def _integrate(a, b, coeff, power):
    # 五点闭型求积在五次及以下多项式上精确，避免与出题端共用原函数法。
    step = Fraction(b - a, 4)
    samples = [coeff * (a + j * step) ** power for j in range(5)]
    return 2 * step * sum(w * y for w, y in zip((7, 32, 12, 32, 7), samples)) / 45


def _integral(skill, text):
    if skill == "primitive":
        coeff, degree, target = _read(
            r"已知 F′\(x\) = ([1-9]\d?)x([²³⁴⁵]?)，F\(0\) = 0。"
            r"把 F\(x\) 写成 ax([²³⁴⁵⁶])，系数 a 是多少？", text,
        )
        if _DEGREE[target] != _DEGREE[degree] + 1:
            raise ValueError
        return (Fraction(int(coeff), _DEGREE[target]),)
    if skill == "sign":
        a, b, slope, offset = _read(
            r"在 \[(-?\d{1,2}), (-?\d{1,2})\] 上，直线 y = (-?[1-9])x( [+-]\d{1,2})?"
            r" 位于横轴下方的区间长度是多少？", text,
        )
        a, b, slope, offset = int(a), int(b), int(slope), int(offset or 0)
        if not a < b or offset % slope or not a < -offset // slope < b:
            raise ValueError
        # 零点为整数，按单位小区间中点的符号逐段累计，所有运算整体放大两倍。
        return (sum(slope * (2 * x + 1) + 2 * offset < 0 for x in range(a, b)),)
    if skill == "area":
        negative, positive = _read(
            r"连续曲线在左段不高于横轴、右段不低于横轴。两段从左到右的积分分别为"
            r" −([1-9]\d?)、([1-9]\d?)。两段与横轴之间的几何面积之和是多少？", text,
        )
        return (int(negative) + int(positive),)
    if skill != "apply":
        raise ValueError
    coeff, degree, a, b = _read(
        r"函数 y = (-?[1-9]\d?)x([³⁵]?) 在区间 \[−([1-9]), ([1-9])\] 上连续。"
        r"依次求该区间上的定积分和曲线与横轴之间的几何面积。", text,
    )
    left = _integrate(-int(a), 0, int(coeff), _DEGREE[degree])
    right = _integrate(0, int(b), int(coeff), _DEGREE[degree])
    return left + right, abs(left) + abs(right)


def _arq(skill, text):
    if skill == "space":
        bits, = _read(r"帧序号用 ([1-9]\d?) 位二进制数表示，编码全部可用。不同的序号共有多少个？", text)
        return (2 ** int(bits),)
    prefix = "帧序号循环使用，全部编码可用，不另设轮次标记。"
    if skill == "apply":
        value, = _read(
            prefix + r"发送窗口为 ([1-9]\d{0,2}) 帧。按题中顺序写出 "
            r"GBN（接收窗口为 1）和SR（两端窗口相等） 所需的最少编号位数。", text,
        )
        window = int(value)
        # 枚举容量，分别验证发送窗口与接收窗口之和能否被序号空间容纳。
        return tuple(next(n for n in range(1, 12) if 2 ** n >= window + receiver)
                     for receiver in (1, window))
    if skill == "gbn":
        bits, = _read(prefix + r"GBN 协议接收窗口为 1 帧，编号占 ([1-9]\d?) 位。发送窗口最大是多少帧？", text)
        return (2 ** int(bits) - 1,)
    if skill == "sr":
        bits, = _read(prefix + r"SR 协议中两端窗口大小相同，编号占 ([1-9]\d?) 位。每端窗口最大是多少帧？", text)
        return (2 ** (int(bits) - 1),)
    raise ValueError


_SOLVERS = {"paging": _paging, "integral": _integral, "arq": _arq}


def verify_original(lesson: str, skill: str, prompt: str, answer: str) -> bool:
    """核对规定模板的基础诊断题及综合变式。格式不符或条件不充分时拒绝通过。"""
    if not all(isinstance(v, str) for v in (lesson, skill, prompt, answer)):
        return False
    if len(prompt) > 1024 or len(answer) > 160:
        return False
    try:
        text, newline, note = prompt.partition("\n")
        expected = _SOLVERS[lesson](skill, text)
        if newline:
            pair = len(expected) == 2
            address = lesson == "paging" and skill != "offset"
            prefix = "按题意依次填两个数，用逗号隔开。" if pair else "填一个数。"
            suffix = "可用十进制或 0x 开头的十六进制。" if address else "可填整数、分数或有限小数。"
            if note != prefix + suffix:
                return False

        # 核算的是题库给出的规范答案，禁止表达式求值和浮点近似。
        values = re.split("[，,]", answer)
        if len(values) != len(expected):
            return False
        for token, value in zip(values, expected):
            token = token.strip()
            if not re.fullmatch(r"-?[0-9]{1,32}(?:/[1-9][0-9]{0,31}|\.[0-9]{1,32})?", token):
                return False
            if Fraction(token) != value:
                return False
        return True
    except (ValueError, KeyError, ZeroDivisionError):
        return False
