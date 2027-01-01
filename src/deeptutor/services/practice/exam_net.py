"""408 纸笔练习的计算机网络部分。先按独立过程核对结果，再打乱选项。"""

from fractions import Fraction
from ipaddress import IPv4Network
from random import Random

from .exam_choice import build_choice


def _choice(rng, topic, stem, result, checked, reason, *distractors):
    if result != checked:
        raise ValueError("网络题的两种计算结果不一致。")
    return build_choice(rng, topic, stem, result, reason, *distractors)


def build(seed: int) -> list[dict]:
    rng = Random(f"network:{seed}")
    questions = []

    n = rng.randrange(30, 131, 10)
    length = n + 28
    datagram = bytes(20) + bytes(8) + bytes(n)
    questions.append(_choice(
        rng, "网络体系结构",
        f"应用层交付 {n} 字节数据，封装成一个 UDP 数据报。IPv4 不带选项且没有分片。"
        "该 IPv4 数据报首部的总长度字段应填多少字节？",
        length, len(datagram),
        f"数据报包括 IPv4 首部 20 字节、UDP 首部 8 字节及应用数据，共 {n} + 8 + 20 = {length} 字节。",
        (n + 8, "仅为 UDP 数据报的长度，未包括外层 IPv4 首部的 20 字节。"),
        (n + 20, "只在应用数据上加了 IPv4 首部，缺少 UDP 首部的 8 字节。"),
        (n + 40, "两层首部合计应为 28 字节。按 40 字节计算多计了 12 字节。"),
    ))

    rate, bits = rng.choice((1200, 2400, 3200, 4800)), rng.choice((3, 4, 5, 6))
    symbols = 1 << bits
    questions.append(_choice(
        rng, "物理层",
        f"某调制方式有 {symbols} 种不同的码元，每种码元对应一个等长的比特串，"
        f"恰好用满全部组合。码元速率为 {rate} 波特，信息传输速率是多少 bit/s？",
        rate * bits, rate * (symbols - 1).bit_length(),
        f"{symbols} 种码元对应每个码元 {bits} 位。传输速率为 {rate} × {bits} = {rate * bits} bit/s。",
        (rate, f"这只是每秒的码元数。每个码元可承载 {bits} 位，超过一位。"),
        (rate * symbols, f"{symbols} 是码元种类数，每个码元的位数应取其以 2 为底的对数。"),
        (rate * (bits - 1), f"每码元仅按 {bits-1} 位计算，只能区分 {symbols//2} 种组合。"),
    ))

    width = rng.randint(4, 8)
    size = 2 ** width
    limit = max(w for w in range(1, size) if len(set(i % size for i in range(2 * w))) == 2*w)
    questions.append(_choice(
        rng, "数据链路层",
        f"选择重传协议中，帧序号占 {width} 位，发送窗口与接收窗口等大。"
        "为使接收端能区分上一轮的重传帧与新帧，每端窗口最多容纳多少帧？",
        size // 2, limit,
        f"序号空间共 {size} 个，前后两轮窗口不能重叠。窗口等大，每端最多容纳 {size} ÷ 2 = {limit} 帧。",
        (size, "单个窗口就用尽全部序号，无法区分前一轮的重传帧。"),
        (size - 1, f"仅留一个序号给下一轮，而接收窗口也需要 {size-1} 个序号。"),
        (limit - 1, f"两个窗口总计只用 {2*limit-2} 个序号，每端还可增加一帧。"),
    ))

    prefix = rng.randint(25, 29)
    block = 1 << (32 - prefix)
    host = rng.randint(1, 256 // block - 1) * block + rng.randint(1, block - 2)
    network = host - host % block
    actual = IPv4Network(f"192.0.2.{host}/{prefix}", strict=False)
    questions.append(_choice(
        rng, "网络层",
        f"某主机的地址为 192.0.2.{host}/{prefix}。其所在子网的广播地址最后一个字节的十进制值是多少？",
        network + block - 1, int(actual.broadcast_address) % 256,
        f"每块有 {block} 个地址。网络号末字节为 {network}，主机位全置 1 得到 {network+block-1}。",
        (host, "这是主机本身的末字节，主机位没有全置 1。"),
        (network, "这是子网起始地址的末字节，主机位全为 0。"),
        (network - 1, f"比本子网起始值 {network} 小 1，属于前一个同长度子网。"),
    ))

    costs = rng.sample(range(2, 18), 3)
    links = [rng.randint(1, 4) for _ in costs]
    paths = [a+b for a, b in zip(links, costs, strict=True)]
    best = min(paths)
    first_reached = next(t for t in range(22) if any(t-a>=b for a,b in zip(links,costs)))
    routes = [
        (a + b, f"经{name}的代价为 {a} + {b}，比最短路径多 {a + b - best}。")
        for name, a, b in zip("甲乙丙", links, costs, strict=True) if a + b > best
    ]
    questions.append(_choice(
        rng, "路由协议",
        f"路由器 X 只有甲、乙、丙三个邻居，链路代价依次为 {links[0]}、{links[1]}、{links[2]}。"
        f"三者通告到网络 N 的距离依次为 {costs[0]}、{costs[1]}、{costs[2]}。"
        "X 与 N 不直连。按距离向量算法，X 更新后到 N 的最小代价是多少？",
        best, first_reached,
        f"分别加上到各邻居的代价，三条路径为 {paths[0]}、{paths[1]}、{paths[2]}，最小值为 {best}。",
        *routes,
        (min(costs), "这是最低通告距离，尚未计入从 X 到邻居的正链路代价。"),
        (max(paths) + 1, f"三条候选路径的代价都不超过 {max(paths)}。"),
        (min(costs) - 1, f"比最低通告距离 {min(costs)} 还小，加上本地链路后不可能得到此值。"),
    ))

    base, one, two = rng.randrange(200, 1000, 100), rng.randrange(2,9)*10, rng.randrange(3,7)*20
    received = set(range(base, base+one)) | set(range(base+one, base+one+two))
    ack = base
    while ack in received:
        ack += 1
    questions.append(_choice(
        rng, "传输层",
        f"TCP 接收方原本期待字节 {base}，现按序收到从该字节开始、长度分别为 {one} 和 {two} 字节的"
        "两段连续数据。此前没有乱序缓存，无其他数据，SYN 和 FIN 均未置位。第二段到达后，累计确认号应为多少？",
        base+one+two, ack,
        f"累计确认号指向下一个期望字节。两段共 {one+two} 字节，因此确认号为 {base} + {one+two} = {ack}。",
        (base + one, "只覆盖了第一段，第二段也已按序收到。"),
        (ack - 1, "这是第二段末字节的序号，确认号还应向前推进一位。"),
        (ack + 1, f"这会把未收到的字节 {ack} 也一并确认。"),
    ))

    mtu = rng.choice((620,820,1020,1500))
    per = (mtu - 20) // 8 * 8
    used = max(8*i for i in range(1,mtu//8+1) if i*8+20 <= mtu)
    questions.append(_choice(
        rng, "网络层",
        f"携带 3400 字节数据的 IPv4 数据报需经 MTU 为 {mtu} 字节的链路。各片首部均为 20 字节，"
        "从头依次按最大可用数据量分片。第二片的片偏移字段值是多少？",
        per//8, used//8,
        f"第一片装入 {per} 字节数据，第二片从该位置开始。偏移以 8 字节为单位，字段值为 {per//8}。",
        (per, "这是相对于原始数据开头的字节数，尚未换算成每单位 8 字节。"),
        (per // 8 + 1, f"换算后从第 {per + 8} 字节偏移处开始，会跳过 8 字节。"),
        (2 * per // 8, "这是前两片装满后第三片的起点，第二片只需跨过第一片。"),
    ))

    count = rng.randint(2,6)
    timeline = ["建立连接","取页面"] + ["取对象"]*count
    questions.append(_choice(
        rng, "应用层",
        f"浏览器用一条新建的 TCP 连接，通过持久、非流水线 HTTP 依次取一个 HTML 页面及其 {count} 个小对象。"
        "忽略 DNS、TLS、处理和发送时间，握手完成即可请求，RTT 恒定。从发起连接到全部收齐至少需几个 RTT？",
        2+count, len(timeline),
        f"TCP 建连需 1 个 RTT。页面及各对象分别需要 1 个 RTT，合计 1 + 1 + {count} = {2+count}。",
        (count, "只计了附属对象，建连和取得 HTML 页面还各需一次往返。"),
        (count + 1, "网页与附属对象的请求次数已计全，但新连接还要完成握手。"),
        (2 * (count + 1), f"每个资源都另算了一次握手。复用同一条连接会省去 {count} 次握手。"),
    ))

    # 逐帧事件时间与窗口周期公式交叉核对。
    delay = rng.randint(3, 6)
    window = rng.randint(3, 6)
    frame_bits = rng.choice((4000, 8000, 10000))
    period = 2*delay+1
    if window * 2 > 16 or window >= period:
        raise ValueError("窗口参数不符合题目条件。")
    starts = []
    for i in range(101):
        ready = starts[i-window] + 1 + delay + delay if i >= window else 0
        starts.append(max(starts[-1]+1 if starts else 0, ready))
    ratio = Fraction(window, period)
    if starts[window] != period or starts[window*10] != period*10 or (
        Fraction(10*window, starts[10*window]) != ratio
    ):
        raise ValueError("窗口时序复核失败。")
    min_window = next(w for w in range(1,17) if w-1+1 >= period)
    width = (2 * min_window - 1).bit_length()
    if min_window != period or width != next(i for i in range(1,16) if 2**i >= 2*period):
        raise ValueError("序号复核失败。")
    questions.append(dict(
        kind="综合题", points=9, topic="数据链路层",
        question=(
            f"一条全双工链路的数据速率为 {frame_bits//1000} Mbit/s，每个数据帧长 {frame_bits} bit。"
            f"单向传播时延为 {delay} ms，确认帧发送时间及处理时间可忽略。采用选择重传协议，"
            f"收发窗口均为 {window} 帧，序号为 4 位。发送方始终有数据，接收端完整收到一帧立即确认，无丢失或误码。\n"
            "（1）第一帧从开始发送到确认返回历时多少毫秒？\n"
            "（2）求当前单向数据帧占用发送链路的长期时间比例。\n"
            "（3）允许同时调整窗口和序号位数。窗口仍等大，要连续不断地发送，窗口至少多大？序号至少几位？"
        ),
        answer=f"（1）{period} ms。（2）{ratio}。（3）每端 {period} 帧，至少 {width} 位。",
        explanation=(
            f"（1）2 分。发送一帧需 1 ms，首帧的确认在 1 + 2 × {delay} = {period} ms 后返回。\n"
            f"（2）3 分。前 {window} ms 连发 {window} 帧，随后窗口用尽，直到首帧被确认。"
            f"每 {period} ms 的发送时间为 {window} ms，利用率为 {ratio}。\n"
            f"（3）4 分。窗口至少覆盖首帧确认返回前的 {period} 个发送时隙。"
            f"等大窗口的序号空间至少为 2 × {period} = {2*period}，故最少 {width} 位。"
        ),
    ))
    return questions
