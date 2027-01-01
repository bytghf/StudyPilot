"""计算机组成原理原创练习。先组题，再用成卷后的题面独立核对数值。"""

from __future__ import annotations

from fractions import Fraction
from random import Random
import re
import struct

from .exam_choice import build_choice as _choice


def _hex(n):
    return f"0x{n:08X}"


def _choices(rng):
    ghz, scale = rng.randint(2, 5), rng.randint(9, 40)
    slow = rng.choice([25, 50, 75])
    low = rng.choice([1, 2, 3])
    high, avg = low + 4, low + slow // 25
    yield _choice(
        rng, "处理器性能",
        f"某处理器主频为 {ghz} GHz。一段程序执行 {scale * ghz} 百万条指令，其中 {slow}% 的指令"
        f"各需 {high} 个时钟周期，其余指令各需 {low} 个时钟周期。忽略其他开销，执行时间为多少毫秒？",
        scale * avg,
        f"平均每条指令需要 ({slow} × {high} + {100 - slow} × {low}) ÷ 100 = {avg} 个周期。"
        f"总周期数除以主频，得到 {scale * ghz} × {avg} ÷ {ghz} = {scale * avg} 毫秒。",
        (scale * low, f"只按每条 {low} 个周期计算，忽略了 {slow}% 的较慢指令。"),
        (scale * high, f"只按每条 {high} 个周期计算，但有 {100-slow}% 的指令用时更短。"),
        (scale * (high + 1), f"此时间要求平均每条指令 {high + 1} 个周期，超过最慢指令的周期数。"),
    )

    x = rng.randrange(27, 112, 2)
    shift = rng.randint(1, 3)
    signed = -x >> shift
    yield _choice(
        rng, "补码移位",
        f"将十进制数 -{x} 表示成 8 位补码，先算术右移 {shift} 位，再符号扩展到 16 位。最终位串的十六进制表示是？",
        f"0x{65536 + signed:04X}",
        f"算术右移用符号位 1 补高位，移位结果为 {signed}。符号扩展后数值不变，"
        f"16 位补码为 0x{65536 + signed:04X}。",
        (f"0x{65537 + signed:04X}", f"该补码表示 {signed+1}。右移负数要向下取整，不能向零截断。"),
        (f"0x{signed & 255:04X}", "高字节为全 0，扩展后成了正数。负数的符号扩展必须补 1。"),
        (f"0x{(256 - x) >> shift:04X}", "这是用 0 填补高位的逻辑右移结果，未保留负号。"),
    )

    exponent, mantissa = rng.randint(3, 8), rng.randint(1, 7)
    raw = 0x80000000 | ((127 + exponent) << 23) | (mantissa << 20)
    magnitude = (8 + mantissa) << (exponent - 3)
    yield _choice(
        rng, "浮点数表示",
        f"按 IEEE 754 单精度格式解释位串 {_hex(raw)}，最高位在左。它表示的十进制数是多少？",
        -magnitude,
        f"符号位为 1，实际指数为 {127 + exponent} - 127 = {exponent}。"
        f"有效数含隐藏位，值为 -(1 + {mantissa}/8) × 2^{exponent} = -{magnitude}。",
        (magnitude, "数值大小相符，但最高位是 1，表示负数。"),
        (-(mantissa << (exponent - 3)), f"仅采用了尾数字段 {mantissa}/8。规格化数必须计入隐藏的整数位 1。"),
        (-2 * magnitude, f"这个数的绝对值大了一倍，对应指数 {exponent + 1}，与阶码减去偏置后的值不符。"),
    )

    depth, bits = rng.choice([32, 64, 128]), rng.choice([4, 8])
    cells, width = rng.choice([256, 512, 1024]), rng.choice([16, 32])
    count = (cells // depth) * (width // bits)
    yield _choice(
        rng, "存储芯片扩展",
        f"用 {depth} K × {bits} 位的存储芯片构成 {cells} K × {width} 位的主存，"
        "不加校验位，每个芯片的全部单元均可用。至少需要多少片？",
        count,
        f"位扩展每组要 {width // bits} 片，字扩展共 {cells // depth} 组，合计 {count} 片。",
        (count // 2, f"按要求位宽组合后仅能提供 {cells // 2} K 个字，容量只有一半。"),
        (count * 2, f"按 {width} 位分组后可容纳 {2 * cells} K 个字，容量多出一倍。"),
        (count + 1, f"各组都已凑足 {width} 位，多出的一片既无需补位，也未要求作为校验片。"),
    )

    rows, busy = rng.choice([1024, 2048, 4096]), rng.choice([125, 250, 500])
    share = rows * busy / 640_000
    yield _choice(
        rng, "动态存储器刷新",
        f"某动态存储器有 {rows} 行，每 64 毫秒内每行恰好刷新一次。每次只刷新一行，独占存储器"
        f" {busy} 纳秒，各次刷新互不重叠。刷新占用总时间的百分比为多少？",
        f"{share:g}%",
        f"总刷新时间为 {rows * busy} 纳秒。除以 64 000 000 纳秒并转为百分数，得到 {share:g}%。",
        (f"{share / 2:g}%", f"相当于只刷新 {rows // 2} 行，不能覆盖整片。"),
        (f"{2 * share:g}%", "这个占比对应每行刷新两次，超过题定的每行一次。"),
        (f"{4 * share:g}%", f"按实际行数反推，每行要占用 {4 * busy} 纳秒，超过题设时长。"),
    )

    two, one = rng.randint(7, 13), rng.randint(70, 150)
    slots = (16 - two) * 64 - one
    yield _choice(
        rng, "扩展操作码",
        f"指令定长 16 位，每个地址字段占 6 位，采用扩展操作码。已有 {two} 种二地址指令和"
        f" {one} 种一地址指令，各地址字段的编码均可任意使用。其余编码最多可安排多少种零地址指令？",
        slots * 64,
        f"二地址操作码有 4 位，剩余 {16 - two} 个前缀。扩展后扣除一地址指令，"
        f"剩下 {slots} 个前缀。每个再扩展 6 位，得到 {slots * 64} 种。",
        (slots, "仅数到可扩展的一地址前缀，每个前缀还有 6 位可用。"),
        ((16 - two) * 4096, f"尚未扣除 {one} 种一地址指令占用的 {one*64} 个编码。"),
        ((slots + 1) * 64, "多计了一个可扩展前缀，会与已分配的一地址指令重叠。"),
    )

    pc, back = 4 * rng.randint(200, 2047), rng.randint(5, 120)
    target = pc + 4 - 4 * back
    yield _choice(
        rng, "相对转移",
        f"某机按字节编址，分支指令首地址为 {_hex(pc)}，指令长 4 字节。转移目标为下一条顺序指令"
        f"的首地址加上位移量乘 4。若 8 位补码位移字段为 0x{256 - back:02X}，转移目标地址是？",
        _hex(target),
        f"位移量为 {256 - back} - 256 = -{back}。基准地址为 {_hex(pc + 4)}，"
        f"减去 {4 * back} 字节，得到 {_hex(target)}。",
        (_hex(target - 4), "这是以当前指令首地址为基准的结果，应先增至下一条指令。"),
        (_hex(pc + 4 - back), f"位移按字节直接相减了 {back}，实际每个单位跨 4 字节。"),
        (_hex(pc + 4 + 4 * (256 - back)), f"把位移当作无符号数 {256-back}。该字段最高位为 1，转移方向应向低地址。"),
    )

    n, k = rng.randint(22, 48), rng.randint(2, 9)
    yield _choice(
        rng, "流水线时序",
        f"五级单发射流水线每级耗时 1 个周期，起初为空。顺序执行 {n} 条指令，发生 {k} 次"
        "互不重叠的数据相关停顿，每次损失 1 个周期，其余时间每周期发射一条。"
        "从首条指令进入到末条指令完成共需多少周期？",
        n + 4 + k,
        f"第一条理想耗时 5 个周期，后续 {n - 1} 条各多 1 个周期。再计入停顿，共 {5 + n - 1 + k} 个周期。",
        (n, "只按每周期发射一条计时，忽略了流水线填充和中途停顿。"),
        (n + 4, f"这是没有停顿的总周期数，还要计入 {k} 个损失周期。"),
        (n + 4 + 2 * k, "每次停顿按两个周期计算，题设每次只损失一个周期。"),
    )

    groups = [rng.randint(3, 5), rng.randint(7, 9), rng.randint(10, 13)]
    widths = [g.bit_length() for g in groups]
    need = sum(widths)
    yield _choice(
        rng, "微指令编码",
        f"微指令采用字段直接编码，三个独立字段分别控制 {groups[0]}、{groups[1]}、{groups[2]} 个互斥微命令。"
        "每个字段还需表示本组无操作。仅这三个字段合计最少需要多少位？",
        need,
        f"每组先增加一种无操作状态，再取能容纳这些状态的最短二进制编码，"
        f"分别需 {widths[0]}、{widths[1]}、{widths[2]} 位，合计 {need} 位。",
        (need - 1, "每个字段都要独立编码，少一位就无法容纳该组微命令及无操作。"),
        (need + 1, "无操作已包含在每个字段的状态数中，无需再添一位。"),
        (sum(groups), "这是为每个微命令各分配一位。组内命令互斥，可以共用编码字段。"),
    )

    mhz, cycles = rng.randrange(80, 241, 20), rng.randrange(100, 801, 100)
    percent = cycles // 100
    yield _choice(
        rng, "中断开销",
        f"主频为 {mhz} MHz 的处理器每秒响应 {mhz * 100} 次设备中断，每次中断处理占用 {cycles} 个"
        "时钟周期，含保存与恢复现场。各次处理互不重叠，所占处理器时间的百分比是多少？",
        f"{percent}%",
        f"每秒中断处理消耗 {mhz * 100 * cycles} 个周期，除以每秒总周期数 {mhz * 1_000_000}，占 {percent}%。",
        (f"{percent / 10:g}%", f"这个比例对应每次中断仅占 {cycles // 10} 个周期，少了九成。"),
        (f"{2 * percent}%", "现场保存与恢复已经计入每次处理时间，处理周期无需翻倍。"),
        (f"{percent * 10}%", f"以每次 {cycles} 个周期反推，这相当于每秒中断 {1000 * mhz} 次。"),
    )

    mhz, setup = rng.randrange(50, 201, 10), rng.choice([8, 16, 32])
    size, elapsed = setup * 16, setup * 5
    speed = size * mhz // elapsed
    yield _choice(
        rng, "总线传输率",
        f"总线频率为 {mhz} MHz，数据阶段每周期传送 32 位。一次 DMA 块传送含 {size} 字节有效数据，"
        f"每块另有 {setup} 个周期的准备开销，无其他等待。连续传送时的有效速率为多少 MB/s？"
        "取 1 MB 为 100 万字节。",
        speed,
        f"每块数据传送需 {size // 4} 个周期，含准备开销共 {elapsed} 个周期。"
        f"有效速率为 {size} × {mhz} ÷ {elapsed} = {speed} MB/s。",
        (mhz * 4, f"这是每周期都传 4 字节的峰值，未扣除 {setup} 个准备周期。"),
        (mhz, "这只相当于平均每周期传 1 字节。每块数据阶段占总周期的五分之四，每个数据周期传 4 字节。"),
        (mhz * 2, "这相当于数据阶段只占一半，实际有效传输占全部周期的五分之四。"),
    )


def _load_answer(code, s, t, displacement, ea, value):
    return (f"（1）操作码 {code}，s = {s}，t = {t}。\n"
            f"（2）位移 {displacement}，有效地址 {_hex(ea)}。\n"
            f"（3）R[{t}] = {_hex(value)}。")


def _load(rng):
    s, t = rng.sample(range(1, 32), 2)
    base = rng.randrange(0x2000, 0x5000, 4)
    disp = -4 * rng.randint(3, 90)
    word = (35 << 26) | (s << 21) | (t << 16) | (disp & 0xFFFF)
    ea = base + disp
    start = ea - 4 * rng.randrange(3)
    octets = rng.sample(range(16, 256), 12)
    data = " ".join(f"{x:02X}" for x in octets)
    value = int.from_bytes(bytes(octets[ea - start:ea - start + 4]), "little")
    return dict(
        kind="综合题", points=11, topic="加载指令译码与访存",
        question=(
            "某 32 位机按字节编址，采用小端存储。加载指令从高位到低位依次为操作码 6 位、"
            "基址寄存器号 s 占 5 位、目的寄存器号 t 占 5 位和补码位移 16 位。位移以字节为单位。"
            "该指令从基址加符号扩展后的位移处读取一个 32 位字，送入 R[t]。\n"
            f"指令字为 {_hex(word)}，执行前 R[s] = {_hex(base)}。"
            f"从地址 {_hex(start)} 起，按地址递增排列的 12 个字节依次为（十六进制）\n{data}\n"
            "（1）用十进制写出操作码、s 和 t。（3 分）\n"
            "（2）求十进制位移和十六进制有效地址。（4 分）\n"
            "（3）指出被改写的寄存器及其十六进制新值。（4 分）"
        ),
        answer=_load_answer(35, s, t, disp, ea, value),
        explanation=(
            f"（1）按字段划分指令字的高 16 位，得到 100011、{s:05b}、{t:05b}，"
            f"各自转为十进制即 35、{s}、{t}。\n"
            f"（2）低 16 位的最高位为 1，故位移为 {disp + 65536} - 65536 = {disp} 字节。"
            f"基址减去 {-disp} 字节得到 {_hex(ea)}。\n"
            f"（3）从所列数据第 {ea - start + 1} 个字节起取连续 4 字节。"
            f"低地址存放低位字节，按从高位到低位排列，写入 R[{t}] 的字为 {_hex(value)}。\n"
            "评分参考　三个字段各 1 分，位移和地址各 2 分，目的寄存器 1 分，数据值 3 分。"
        ),
    )


def _cache_answer(tag, index, offset, trace, average):
    return (f"（1）标记 {tag} 位，组号 {index} 位，块内偏移 {offset} 位。\n"
            f"（2）{trace}，命中 {trace.count('中')} 次。\n"
            f"（3）平均读时间 {average} 纳秒。")


def _cache(rng):
    size, block = rng.choice([4, 8, 16]), rng.choice([32, 64, 128])
    sets = size * 1024 // (2 * block)
    offset, index = block.bit_length() - 1, sets.bit_length() - 1
    tag = 32 - index - offset
    base = rng.randint(1, sets - 2)
    a, b, c = rng.sample([base + i * sets for i in range(1, 9)], 3)
    d = base + 1
    layout = rng.choice(["ABACDABDAC", "ABACDBACDA", "ABDACBABDC", "ABDABCBADC"])
    blocks = [dict(A=a, B=b, C=c, D=d)[v] for v in layout]
    hit, penalty = rng.randint(1, 4), rng.randrange(40, 121, 10)
    cache, trace = {}, ""
    for value in blocks:
        group = cache.setdefault(value % sets, [])
        if value in group:
            trace += "中"
            group.remove(value)
        else:
            trace += "失"
            if len(group) == 2:
                group.pop(0)
        group.append(value)
    misses = trace.count("失")
    avg = hit + penalty * misses // len(blocks)
    return dict(
        kind="综合题", points=12, topic="组相联映射与替换",
        question=(
            f"某机按字节编址，物理地址 32 位。数据 Cache 容量为 {size} KiB（不含标记），"
            f"块大小 {block} 字节，采用二路组相联。组号由主存块号的低位确定，组内按最近最少使用"
            "（LRU）替换。初始为空，不预取。每次读先查 Cache，"
            f"耗时 {hit} 纳秒，未命中时另耗 {penalty} 纳秒完成装入并返回数据。\n"
            f"依次访问以下主存块的首字节，块号均为十进制\n{'，'.join(map(str, blocks))}\n"
            "（1）求物理地址中标记、组号和块内偏移的位数。（4 分）\n"
            "（2）用“中”或“失”按顺序记录每次是否命中，并给出命中次数。（5 分）\n"
            "（3）求本次访问序列的平均读时间。（3 分）"
        ),
        answer=_cache_answer(tag, index, offset, trace, avg),
        explanation=(
            f"（1）共有 {size} × 1024 ÷ {block} ÷ 2 = {sets} 组。"
            f"块内偏移占 {offset} 位，组号占 {index} 位，余下 {tag} 位为标记。\n"
            f"（2）块号对 {sets} 取余。{a}、{b}、{c} 同属第 {base} 组，{d} 属第 {base + 1} 组，"
            "组号从 0 开始。每次命中将该块记为最近使用，装入时若满则淘汰组内最久未用的块。"
            f"结果为 {trace}，未命中 {misses} 次。\n"
            f"（3）平均读时间为 {hit} + {misses} ÷ 10 × {penalty} = {avg} 纳秒。\n"
            "评分参考　组数 1 分，三个字段各 1 分，映射关系 2 分，命中序列及次数 3 分，"
            "平均时间列式 2 分，结果 1 分。"
        ),
    )


def _numbers(stem):
    return [int(token, 0) for token in re.findall(r"0x[0-9A-F]+|[0-9]+", stem)]


def _choice_key(topic, stem):
    """从已排好题面的数据反算数值，独立于命题参数。"""
    values = _numbers(stem)
    if topic == "处理器性能":
        clock, count, part, slow, fast = values
        slow_count = count * 10000 * part
        ticks = slow_count * slow + (count * 1_000_000 - slow_count) * fast
        return str(Fraction(ticks, clock * 1_000_000))
    if topic == "补码移位":
        magnitude, width, shift, final = values
        if width != 8 or final != 16 or not 1 <= shift <= 3 or not 1 <= magnitude <= 128:
            raise ValueError
        encoded = f"{(1 << width) - magnitude:08b}"
        expanded = encoded[0] * (final - width + shift) + encoded[:-shift]
        return f"0x{int(expanded, 2):04X}"
    if topic == "浮点数表示":
        _, bits = values
        return str(int(struct.unpack(">f", bits.to_bytes(4, "big"))[0]))
    if topic == "存储芯片扩展":
        small, narrow, large, wide = values
        return str(Fraction(large * wide, small * narrow))
    if topic == "动态存储器刷新":
        rows, period, hold = values
        share = Fraction(hold * 100, period * 1_000_000) * rows
        return f"{float(share):g}%"
    if topic == "扩展操作码":
        width, bits, two, one = values
        if (width, bits) != (16, 6):
            raise ValueError
        return str(2 ** width - two * 2 ** (2 * bits) - one * 2 ** bits)
    if topic == "相对转移":
        pc, length, scale, _, offset = values
        delta = int.from_bytes(bytes([offset]), "big", signed=True)
        return _hex(pc + length + delta * scale)
    if topic == "流水线时序":
        _, count, bubbles, cost = values
        slots = [0] * 5
        for i in range(count):
            slots[0] += 1 + cost * (0 < i <= bubbles)
            for j in range(1, 5):
                slots[j] = max(slots[j], slots[j - 1]) + 1
        return str(slots[-1])
    if topic == "微指令编码":
        return str(sum(next(w for w in range(1, 8) if 2 ** w >= v + 1) for v in values))
    if topic == "中断开销":
        mhz, frequency, ticks = values
        return str(Fraction(ticks, mhz * 1_000_000) * frequency * 100) + "%"
    if topic == "总线传输率":
        mhz, bus, size, overhead, _, _ = values
        elapsed_us = Fraction(overhead, mhz) + Fraction(size * 8, mhz * bus)
        return str(size / elapsed_us)
    raise ValueError


def _read_load(stem):
    word, base, start = map(lambda s: int(s, 16), re.findall(r"0x[0-9A-F]{8}", stem))
    code, low = divmod(word, 1 << 26)
    s, low = divmod(low, 1 << 21)
    t, unsigned = divmod(low, 1 << 16)
    displacement = unsigned - (1 << 16) if unsigned >= 32768 else unsigned
    ea = base + displacement
    data = bytes.fromhex(stem.splitlines()[2])
    if len(data) != 12 or ea % 4 or not 0 <= ea - start <= 8:
        raise ValueError
    value = sum(data[ea - start + j] * 256 ** j for j in range(4))
    return _load_answer(code, s, t, displacement, ea, value)


def _read_cache(stem):
    lines = stem.splitlines()
    width, size, block, hit, extra = _numbers(lines[0])
    seq = list(map(int, lines[2].split("，")))
    if len(seq) != 10 or (size, block) not in (
        (s, b) for s in (4, 8, 16) for b in (32, 64, 128)
    ):
        raise ValueError
    offset = next(n for n in range(10) if 2 ** n == block)
    index = next(n for n in range(12) if block * 2 * 2 ** n == size * 1024)
    mask = 2 ** index - 1
    # 用重用距离验证 LRU，不维护命题端的替换队列。
    trace, elapsed = "", 0
    for pos, current in enumerate(seq):
        history = seq[:pos]
        recent = []
        if current in history:
            since = history[::-1].index(current)
            recent = history[pos - since:]
        distinct = {v for v in recent if v & mask == current & mask}
        found = current in history and len(distinct) < 2
        trace += "中" if found else "失"
        elapsed += hit if found else hit + extra
    return _cache_answer(width - offset - index, index, offset, trace, Fraction(elapsed, len(seq)))


def verify(item: dict) -> bool:
    """检查本模块生成的题目。无法恢复数值或选项不唯一时拒绝通过。"""
    try:
        topic, stem = item["topic"], item["question"]
        if not item["explanation"].strip() or len(stem) > 2000:
            return False
        if item["kind"] == "选择题" and item["points"] == 2:
            question, *rows = stem.splitlines()
            if len(rows) != 4 or any(not r.startswith(c + ". ") for c, r in zip("ABCD", rows)):
                return False
            options = [r[3:] for r in rows]
            if len(set(options)) != 4:
                return False
            expected = "ABCD"[options.index(_choice_key(topic, question))]
        elif item["kind"] == "综合题" and topic == "加载指令译码与访存" and item["points"] == 11:
            expected = _read_load(stem)
        elif item["kind"] == "综合题" and topic == "组相联映射与替换" and item["points"] == 12:
            expected = _read_cache(stem)
        else:
            return False
        return expected == item["answer"]
    except (KeyError, IndexError, TypeError, ValueError, ArithmeticError, AttributeError, StopIteration):
        return False


def build(seed: int) -> list[dict]:
    if type(seed) is not int or seed < 0:
        raise ValueError("试卷序号应为非负整数。")
    rng = Random(f"co:1:{seed}")
    items = [*_choices(rng), _load(rng), _cache(rng)]
    for item in items:
        if not verify(item):
            raise ValueError(f"计算机组成原理的“{item['topic']}”未通过独立复核。")
    return items
