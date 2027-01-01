"""408 原创操作系统试题。按参数构造题面，独立复核后再确定正确选项。"""

from __future__ import annotations

from itertools import product
from random import Random

from .exam_choice import build_choice


def _check(calculated, verified):
    if calculated != verified:
        raise ValueError("操作系统题的独立验算未通过，请重新组卷。")


def _choice(rng, topic, stem, answer, verified, explanation, *distractors):
    _check(answer, verified)
    return build_choice(rng, topic, stem, answer, explanation, *distractors)


def _process(rng):
    n = rng.randint(3, 7)
    answer = (1 << n) - 1
    alive = 1
    created = 0
    for _ in range(n):
        created += alive
        alive += alive
    return _choice(
        rng, "进程创建",
        f"初始仅有一个进程。此后共进行 {n} 轮，每轮开始时存在的每个进程都成功创建一个子进程。"
        "新子进程从下一轮才参与创建，所有进程均未退出。总共新建了多少个进程？",
        answer, created,
        f"每轮结束时进程总数翻倍。共 2 的 {n} 次方，即 {answer + 1} 个进程，"
        f"扣除最初的一个，共新建 {answer} 个。",
        (answer + 1, "这是最后存活的进程总数，包括初始进程。"),
        (answer - 1, "总数只包含一个初始进程，扣除两个会少算一个新进程。"),
        (1 << (n - 1), f"这是第 {n} 轮单独创建的子进程数，先前各轮创建的进程也要累计。"),
    )


def _sjf(rng):
    a, b, c = rng.randint(5, 10), rng.randint(7, 12), rng.randint(2, 5)
    answer = a + c - 1
    ready, clock, wait = [(0, a), (1, b), (2, c)], 0, 0
    while ready:
        job = min((x for x in ready if x[0] <= clock), key=lambda x: x[1])
        ready.remove(job)
        for _ in range(job[1]):
            wait += int((1, b) in ready and clock >= 1)
            clock += 1
    return _choice(
        rng, "非抢占式短作业优先",
        f"单处理机采用非抢占式短作业优先。甲、乙、丙分别在 0、1、2 ms 到达，"
        f"各需连续运行 {a}、{b}、{c} ms，无其他作业，忽略调度开销。乙的等待时间是多少 ms？",
        answer, wait,
        f"甲在 0 时刻独占处理机，运行到 {a} ms。此后丙比乙短，先运行 {c} ms。"
        f"乙在 {a + c} ms 开始，减去到达时刻 1 ms，等待 {answer} ms。",
        (a - 1, f"这只算到甲结束。丙已经到达且比乙短，乙还需等待 {c} ms。"),
        (a + c, "这是乙开始执行的时刻，乙从 1 ms 到达后才进入等待。"),
        (answer + b, f"这是乙的周转时间，包含实际运行的 {b} ms。"),
    )


def _semaphore(rng):
    slots = rng.randint(3, 8)
    released = rng.randint(1, slots - 1)
    n = slots + released + rng.randint(2, 6)
    answer = n - slots - released
    free, blocked = slots, []
    for i in range(n):
        if free:
            free -= 1
        else:
            blocked.append(i)
    for _ in range(released):
        blocked.pop(0)
    return _choice(
        rng, "信号量与阻塞队列",
        f"某计数信号量初值为 {slots}，只用于分配同类设备。{n} 个进程各执行一次 P 操作。"
        f"待全部请求发出后，已有设备的进程中有 {released} 个各执行一次 V 操作。"
        "被唤醒者不再申请或释放设备。仍阻塞在该信号量上的进程有几个？",
        answer, len(blocked),
        f"最初 {slots} 次请求成功，余下 {n - slots} 个进程阻塞。"
        f"每次释放唤醒一个进程，故剩余 {n - slots} - {released} = {answer} 个。",
        (n - slots, "这是所有请求刚发出时的阻塞数，还未处理任何释放。"),
        (n - released, f"只扣除了被唤醒者，最先取得 {slots} 台设备的进程也不在等待队列。"),
        (answer - 1, f"要达到此数须唤醒 {released + 1} 个进程，超过实际释放次数。"),
    )


def _deadlock(rng):
    n, limit = rng.randint(3, 5), rng.randint(3, 5)
    answer = n * (limit - 1) + 1
    # 穷举所有尚未满足需求的进程所持资源向量。
    max_stuck = max(sum(held) for held in product(range(limit), repeat=n))
    return _choice(
        rng, "单类资源与死锁",
        f"系统中仅有一种互斥且不可抢占的资源，{n} 个进程各需 {limit} 个该资源才能完成。"
        "每次只申请一个，持有的资源在完成后全部释放。为保证任意合法申请次序下均不发生资源死锁，至少需多少个资源？",
        answer, max_stuck + 1,
        f"各进程都持有 {limit - 1} 个时，共占用 {answer - 1} 个，若资源用尽可全部等待。"
        f"再增加一个就能让至少一个进程满足需求，完成后释放资源。故最少为 {answer} 个。",
        (answer - 1, f"每个进程都能持有 {limit - 1} 个后共同等待，系统没有空闲资源。"),
        (n * limit, "这个数量能同时满足全部进程。只需保证有进程可先完成并释放资源。"),
        (answer + 1, "少一个也能打破每人仅差一个的僵局，所以还有富余。"),
    )


def _lru(rng):
    a, b, c, d, e = rng.sample(range(10), 5)
    seq = [a, b, c, a, d, b, d, e, b, rng.choice((a, c, e)), d]
    frames, misses = [], []
    for i, page in enumerate(seq, 1):
        if page in frames:
            frames.remove(page)
        else:
            misses.append(i)
            if len(frames) == 3:
                frames.pop(0)
        frames.append(page)
    # 复核时不维护页框，检查同一页两次访问间不同页的数量。
    previous, faults = {}, 0
    for i, page in enumerate(seq):
        if page not in previous or len(set(seq[previous[page] + 1:i])) >= 3:
            faults += 1
        previous[page] = i
    n = len(misses)
    return _choice(
        rng, "LRU 页面置换",
        "某进程分配了 3 个初始为空的页框，采用局部 LRU 置换。访问页号依次为 "
        + "、".join(map(str, seq)) + "。首次装入也记为缺页，共发生几次缺页？",
        n, faults,
        "装入或命中后将该页记为最近使用，满框时淘汰最久未访问页。"
        "缺页出现在第 " + "、".join(map(str, misses)) + f" 次访问，共 {n} 次。",
        (len(misses) - 3, "只计了页框占满以后的置换，开头三次首次装入也都缺页。"),
        (len(set(seq)), "这只统计不同页号，已被淘汰的页再次访问时仍需重新装入。"),
        (n - 1, f"截至第 {misses[-1] - 1} 次访问已累计到此数，第 {misses[-1]} 次还要装入页 {seq[misses[-1]-1]}。"),
        (len(seq), f"这是全部访问次数。第 4 次访问页 {a} 时仍在页框中，已发生命中。"),
    )


def _tlb(rng):
    hit = rng.choice((75, 80, 85, 90, 95))
    lookup, ram = rng.randint(1, 3) * 5, rng.randint(4, 8) * 20
    extra = (100 - hit) * ram // 100
    answer = lookup + ram + extra
    total = sum(lookup + ram + (0 if i < hit else ram) for i in range(100))
    return _choice(
        rng, "快表与平均访存时间",
        f"一级页表常驻内存。快表查询需 {lookup} ns，命中率为 {hit}%，一次主存访问需 {ram} ns。"
        "快表和主存串行访问，无缺页，不计更新开销。读取一个不跨页的数据平均需要多少 ns？",
        answer, total / 100,
        f"每次都查快表并读取一次数据，未命中时另查一次主存页表。"
        f"平均耗时为 {lookup} + {ram} + {100 - hit}% × {ram} = {answer} ns。",
        (ram + extra, f"遗漏了每次必需的快表串行查询，耗时 {lookup} ns。"),
        (lookup + ram, f"这是命中时的耗时，未计入 {100 - hit}% 的额外页表访问。"),
        (lookup + 2 * ram, f"这是未命中时的耗时，有 {hit}% 的访问可省去一次查主存页表。"),
        (ram, "这是读取数据本身的时间，地址转换还需要额外开销。"),
    )


def _partition(rng):
    need = rng.randint(4, 12) * 4
    delta = rng.sample(range(2, need - 1), 3)
    larger = [need + d for d in delta]
    holes = [need - 1, *larger]
    rng.shuffle(holes)
    answer = min(larger) - need
    residuals = [h - need for h in holes if h >= need]
    return _choice(
        rng, "动态分区与最佳适应",
        "空闲分区按起址递增排列，大小依次为 " + "、".join(map(str, holes)) +
        f" KiB，彼此不相邻。用最佳适应算法为一个进程分配 {need} KiB，允许任意分割。"
        "被选中分区剩余的空间为多少 KiB？",
        answer, min(residuals),
        f"先排除小于 {need} KiB 的分区。能容纳请求的最小分区为 {min(larger)} KiB，"
        f"分配后剩余 {min(larger)} - {need} = {answer} KiB。",
        *((d, f"这是选用 {need + d} KiB 分区时的剩余量，还有更小的可用分区 {min(larger)} KiB。")
          for d in delta if d != answer),
        (need - 1, f"这是原本就小于 {need} KiB 的空闲分区，无法装入该进程。"),
    )


def _inode(rng):
    size, direct = rng.choice((1, 2, 4)), rng.randint(5, 12)
    cap = size * 1024 // 4
    tail = rng.randint(1, 4 * cap)
    count = direct + cap + tail
    leaves = (tail + cap - 1) // cap
    answer = 2 + leaves
    used = set()
    for i in range(direct, count):
        if i < direct + cap:
            used.add("一次间接")
        else:
            used.add("二次间接根")
            used.add((i - direct - cap) // cap)
    return _choice(
        rng, "文件多级索引",
        f"文件索引结点含 {direct} 个直接地址、一个一次间接地址和一个二次间接地址，"
        f"按此顺序分配。盘块大小为 {size} KiB，块号占 4 字节，索引块只存块号。"
        f"无空洞文件已占 {count} 个数据块，不计索引结点，另需多少个索引块？",
        answer, len(used),
        f"每个索引块可存 {cap} 个块号。一次间接使用 1 块，二次间接根使用 1 块。"
        f"剩余 {tail} 个数据块需要 {leaves} 个末级索引块，合计 {answer} 块。",
        (leaves, "只计入了二次间接中的末级索引块，未包括二次间接根和一次间接块。"),
        (leaves + 1, "这只够覆盖二次间接的根和末级索引块，还需一个一次间接块。"),
        (answer + 1, f"末级已有 {leaves} 块，合计可指向 {leaves * cap} 个数据块，不必再加一块。"),
    )


def _bitmap(rng):
    size = rng.choice((1, 2, 4))
    capacity = 8192 * size
    within = rng.randint(10, capacity - 2)
    block = rng.randint(2, 8) * capacity + within
    answer = block % capacity
    byte, bit = divmod(block, 8)
    return _choice(
        rng, "位示图空间管理",
        f"磁盘每块 {size} KiB，位示图按盘块号顺序用一位表示一块，连续存放在若干完整盘块中。"
        f"盘块号和块内位序都从 0 开始。表示 {block} 号盘块的位，在其所在位示图块内的位序是多少？",
        answer, 8 * (byte % (1024 * size)) + bit,
        f"每块位示图能表示 {capacity} 个盘块。对盘块号取余，"
        f"{block} 除以 {capacity} 的余数为 {answer}，即块内位序。",
        (answer + 1, "这是从 1 起算的位置，块内位序按题设从 0 开始。"),
        (answer // 8, f"这是所在字节的序号，还要乘 8 并加上字节内的位序 {bit}。"),
        (answer - 1, f"该位标记的是相邻的 {block - 1} 号盘块，目标在它之后一位。"),
    )


def _dma(rng):
    group = rng.choice((4, 8, 16))
    chunks = rng.randint(3, 12)
    size = group * chunks + rng.randint(1, group - 1)
    answer = (size + group - 1) // group
    remaining, interrupts = size, 0
    while remaining:
        remaining -= min(remaining, group)
        interrupts += 1
    return _choice(
        rng, "DMA 与中断",
        f"设备用 DMA 向内存连续输入 {size} KiB 数据，单次最多传输 {group} KiB，"
        "每次按剩余量尽可能多传，末次允许不足。每次传输结束只产生一次完成中断，"
        "不计其他中断。CPU 共收到多少次完成中断？",
        answer, interrupts,
        f"{size} KiB 包含 {chunks} 个完整批次，还有 {size % group} KiB 需一次传输。"
        f"因此共收到 {answer} 次中断。",
        (chunks, f"只覆盖了 {chunks * group} KiB，尚有最后一批没有传输。"),
        (answer + 1, "最后的不满批次也只触发一次完成中断，全部传完后没有额外中断。"),
        (size, f"这是以 KiB 为单位的数据量，一批可以完成 {group} KiB 的传输。"),
    )


def _disk(rng):
    head = rng.randint(70, 119)
    a, b = rng.randint(6, 15), rng.randint(6, 17)
    c, d = rng.randint(22, 34), rng.randint(5, 25)
    queue = [head + c, head - a - b, head + c + d, head - a]
    order = [head - a, head - a - b, head + c, head + c + d]
    fcfs = 4 * c + 3 * a + 2 * b + 2 * d
    sstf = 2 * a + 2 * b + c + d
    rpm = rng.choice((6000, 7500, 10000))
    latency = 30000 // rpm
    tenths = sstf + 40 * (latency + 1)

    # 按请求逐步模拟，不使用构造队列时的位移参数。
    _check(fcfs, sum(abs(x - y) for x, y in zip([head] + queue, queue)))
    waiting, position, track, distance, duration = queue.copy(), head, [], 0, 0
    while waiting:
        dest = min(waiting, key=lambda x: abs(x - position))
        waiting.remove(dest)
        track.append(dest)
        distance += abs(dest - position)
        duration += abs(dest - position) + 300000 // rpm + 10
        position = dest
    _check((order, sstf, tenths), (track, distance, duration))
    visits = "、".join(map(str, order))
    return dict(
        kind="综合题", points=7, topic="磁盘调度与访问时间",
        question=(
            f"磁头初始位于 {head} 号柱面，已有四个请求，按到达先后访问 "
            + "、".join(map(str, queue)) + " 号柱面，此后没有新请求。"
            f"每跨一个柱面用时 0.1 ms，无额外启动开销。磁盘转速为 {rpm} 转/分。"
            "每个请求的平均旋转延迟按半圈估计，传输耗时均为 1 ms，各阶段不重叠。\n"
            "（1）按先来先服务（FCFS），磁头共跨越多少个柱面？（2 分）\n"
            "（2）按最短寻道时间优先（SSTF），写出服务顺序及总移动量。（3 分）\n"
            "（3）按 SSTF，估算从开始服务到全部请求完成的总时间。（2 分）"
        ),
        answer=(
            f"（1）{fcfs} 个柱面。\n（2）{visits}，共 {sstf} 个柱面。\n"
            f"（3）{tenths / 10:.1f} ms。"
        ),
        explanation=(
            f"评分参考\n（1）从初始位置依次取相邻柱面差的绝对值（1 分），"
            f"{c} + {c+a+b} + {a+b+c+d} + {a+c+d} = {fcfs}（1 分）。\n"
            f"（2）每次选离当前磁头最近的请求，依次为 {visits}（2 分）。"
            f"总移动量为 {a} + {b} + {a+b+c} + {d} = {sstf}（1 分）。\n"
            f"（3）平均旋转延迟为 60000 / {rpm} / 2 = {latency} ms（1 分）。"
            f"总耗时为 {sstf} × 0.1 + 4 × ({latency} + 1) = {tenths/10:.1f} ms（1 分）。"
        ),
    )


def _paging(rng):
    shift = rng.choice((12, 13))
    size = 1 << shift
    index_bits = shift - 2
    top_bits = 32 - shift - index_bits
    directory = rng.randrange(1, 1 << top_bits)
    index = rng.randrange(1, 1 << index_bits)
    offset = rng.randrange(1, size)
    virtual = (directory << (index_bits + shift)) | (index << shift) | offset
    frame, alt1, alt2 = rng.sample(range(10, 1024), 3)
    entries = [(directory, index, frame), (directory ^ 1, index, alt1), (directory, index ^ 1, alt2)]
    rng.shuffle(entries)
    physical = (frame << shift) | offset
    # 独立按页大小和每表项数做除法，再按题面查表。
    slots = size // 4
    vpn, delta = divmod(virtual, size)
    first, second = divmod(vpn, slots)
    mapping = {(x, y): f for x, y, f in entries}
    _check(1 << top_bits, (2**32 // size) // slots)
    _check(1 << index_bits, slots)
    _check((directory, index, offset, physical),
           (first, second, delta, mapping[first, second] * size + delta))
    rows = "，".join(f"({x}, {y}) 对应 {f}" for x, y, f in entries)
    return dict(
        kind="综合题", points=8, topic="二级页表寻址",
        question=(
            f"某系统按字节编址，虚拟地址为 32 位，页大小为 {size // 1024} KiB。"
            "采用二级页表，每张二级页表恰占一页，每个页表项占 4 字节。"
            "虚拟地址从高位到低位依次为页目录号、二级页表索引和页内偏移。"
            "索引均从 0 开始。以下有效映射按（页目录号，二级页表索引）给出十进制页框号。\n"
            f"{rows}。\n（1）三个字段各占多少位？（2 分）\n"
            f"（2）将虚拟地址 0x{virtual:08X} 的三个字段分别写成十进制数。（3 分）\n"
            "（3）写出查得的页框号及最终的十进制物理地址。（3 分）"
        ),
        answer=(
            f"（1）{top_bits} 位、{index_bits} 位、{shift} 位。\n"
            f"（2）{directory}、{index}、{offset}。\n（3）页框号 {frame}，物理地址 {physical}。"
        ),
        explanation=(
            f"评分参考\n（1）一页有 {size} 字节，偏移占 {shift} 位（1 分）。"
            f"每表有 {slots} 项，索引占 {index_bits} 位，目录号占其余 {top_bits} 位（1 分）。\n"
            f"（2）虚拟地址转为十进制是 {virtual}，除以 {size} 得虚页号 {vpn}、余数 {offset}。"
            f"虚页号再除以 {slots}，商为 {directory}，余数为 {index}。三个字段各 1 分。\n"
            f"（3）两个索引共同定位到页框 {frame}（1 分），"
            f"页框起始地址为 {frame} × {size} = {frame * size}（1 分）。"
            f"加上偏移 {offset} 得 {physical}（1 分）。"
        ),
    )


def build(seed: int) -> list[dict]:
    rng = Random(seed)
    return [
        fn(rng) for fn in (
            _process, _sjf, _semaphore, _deadlock, _lru, _tlb, _partition, _inode,
            _bitmap, _dma, _disk, _paging,
        )
    ]
