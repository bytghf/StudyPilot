"""四科模拟卷的分难度变式。先独立复算，再用原卷题号和分值装配。"""

from __future__ import annotations

from collections import deque
from itertools import permutations
from math import ceil
from random import Random


def _check(expected, actual):
    if expected != actual:
        raise ValueError("变式答案复核不一致，停止组卷。")


def _join(numbers):
    return "、".join(map(str, numbers))


def _choice(rng, topic, stem, value, other, explanation, wrong, reason):
    _check(value, other)
    # 只用本题给出的候选值；去重后不足四个时，拒绝以无关数字凑齐。
    choices = list(dict.fromkeys([value, *wrong]))[:4]
    _check(len(choices), 4)
    _check(all(n >= 0 for n in choices), True)
    rng.shuffle(choices)
    options, notes = [], [explanation]
    for letter, n in zip("ABCD", choices):
        options.append(f"{letter}. {n}")
        verdict = "正确" if n == value else "错误"
        notes.append(f"{letter}. {verdict}（{n}）。{reason(n)}")
    return dict(topic=topic, question="\n".join([stem, *options]),
                answer="ABCD"[choices.index(value)], explanation="\n".join(notes))


def _project(rng, level):
    # AOE 网有两个汇合点，用三条完整路径独立复核工期和时差。
    a, b, c, d, e = rng.sample(range(2, 13), 5)
    changed = rng.randint(3, 6) if level == 2 else 0
    stem = (
        "某工程的活动在有向边上，边权为工期（天），只有下列活动。"
        f"A 到 B 为 {a}，A 到 C 为 {b}，B 到 C 为 {c}，B 到 D 为 {d}，C 到 D 为 {e}。"
        "无资源限制，A 从第 0 天开始，活动可并行。"
    )
    if changed:
        stem += f"若活动 B 到 C 额外耗时 {changed} 天，"
    paths = (a + d, a + c + changed + e, b + e)
    critical = max(paths)
    finish = max(a + d, max(b, a + c + changed) + e)
    slack = level == 1 and rng.choice((True, False))
    if slack:
        stem += "不推迟总工期时，活动 A 到 C 最多能延迟开工多少天？"
        result = finish - e - b
        checked = max(i for i in range(critical + 1) if max(*paths[:2], b + i + e) == critical)
        note = f"最迟完成 C 的时刻是 {finish - e}，故可推迟 {result} 天。"
    elif changed:
        stem += "总工期比原来增加多少天？"
        before = max(a + d, max(b, a + c) + e)
        result = finish - before
        checked = critical - max(a + d, a + c + e, b + e)
        note = f"原工期 {before} 天，新工期 {finish} 天，增加 {result} 天。"
    else:
        stem += "工程最早可在第几天完成？"
        result, checked = finish, critical
        note = f"取最大值得 {result} 天。"
    if changed:
        wrong = [0, changed, changed - 1, 1]
    elif slack:
        wrong = [result + 1, max(0, result - 1), result + b, 0, result + 2]
    else:
        wrong = [*paths, result - 1, result + 1, result - 2]

    def reason(days):
        if slack:
            end = b + days + e
            if end == finish:
                return f"A-C-D 恰在第 {end} 天完成，再迟就延误。"
            if end < finish:
                return f"A-C-D 在第 {end} 天完成，仍可推迟 {finish-end} 天。"
            return f"A-C-D 将到第 {end} 天才完成，超期 {end-finish} 天。"
        trial = before + days if changed else days
        if trial < finish:
            return f"第 {trial} 天最长路径还差 {finish-trial} 天。"
        if trial > finish:
            return f"第 {trial} 天比所有路径均完工的时刻晚 {trial-finish} 天。"
        return f"三条路径都可在第 {trial} 天内完成，最长路径恰好用尽工期。"

    return _choice(rng, "关键路径", stem, result, checked,
                   f"A-B-D、A-B-C-D、A-C-D 分别需 {_join(paths)} 天。" + note,
                   wrong, reason)


def _hash(rng, level):
    m = rng.choice((11, 13, 17))
    start = m - rng.randint(1, 3)
    n = rng.randint(4, 6)
    offsets = [0, 0] + [rng.randint(0, i) for i in range(2, n)]
    keys = [m * (i + 1) + start + k for i, k in enumerate(offsets)]
    table = [None] * m
    for x in keys:
        p = x % m
        while table[p] is not None:
            p = (p + 1) % m
        table[p] = x
    stem = (f"初始空散列表长 {m}，槽号从 0 起，散列地址为关键字除以表长的余数。"
            f"冲突后循环向后逐槽探查。依次插入 {_join(keys)}。")
    if level == 0:
        value = table.index(keys[-1])
        checked = (start + n - 1) % m
        stem += "最后一个关键字最终存入几号槽？"
        note = f"从 {start} 号槽起连续占用 {n} 个槽，越界回绕后最后一个位于 {value} 号。"
    else:
        seek = rng.randrange(0, n - 1)
        x = m * (n + 3) + start + seek
        if level == 2:
            deleted = keys[rng.randrange(seek, n)]
            table[table.index(deleted)] = "删除"
            stem += f"将 {deleted} 的槽标记为已删除，遇到此标记要继续探查。"
        value = 1
        while table[(x + value - 1) % m] is not None:
            value += 1
        checked = n - seek + 1
        stem += f"查找 {x} 直至遇见从未使用的槽，含最后的空槽共探查几次？"
        note = (f"从 {x % m} 号槽查起。原有 {n} 个连续占用的槽，"
                f"起点前已有 {seek} 个，计入最后的空槽，共 {value} 次。")
    if level == 0:
        wrong = [(start+n) % m, start, keys[-1] % m, (value-1) % m]

        def reason(slot):
            if slot == value:
                return f"从 {keys[-1] % m} 号起探查，这是插入时首个空槽。"
            if table[slot] is None:
                return f"此槽仍空闲，探查已在 {value} 号停止。"
            return f"此槽已存入 {table[slot]}，不能覆盖。"
    else:
        wrong = [value-1, min(n+1, value+1), n, 2, 1, 3]

        def reason(count):
            slot = (x + count - 1) % m
            if count == value:
                return f"第 {count} 次到达 {slot} 号，从未使用，应计入后停止。"
            if count > value:
                return f"在 {(start+n) % m} 号已遇空槽，多算 {count-value} 次。"
            status = "带删除标记" if table[slot] == "删除" else f"存有 {table[slot]}"
            return f"第 {count} 次到达 {slot} 号，该槽{status}，还需探查。"
    return _choice(rng, "线性探查散列", stem, value, checked, note, wrong, reason)


def _complement(rng, level):
    x, y = rng.randint(80, 126), rng.randint(60, 103)
    subtract = rng.choice((True, False))
    raw = ((-x) if subtract else x) & 255
    op = "减去" if subtract else "加上"
    expression = f"0x{raw:02X} {op} 0x{y:02X}"
    stem = f"用 8 位寄存器执行 {expression}，仅保留低 8 位。"
    exact = -x - y if subtract else x + y
    bits = exact % 256
    # 独立用逐位全加器处理补码减法与加法。
    operand, carry = (255 - y, 1) if subtract else (y, 0)
    check = 0
    for s in range(8):
        total = ((raw >> s) & 1) + ((operand >> s) & 1) + carry
        check += (total & 1) << s
        carry = total >> 1
    if level == 0:
        value, checked = bits, check
        stem += "将结果作为无符号数，十进制值是多少？"
        note = f"低 8 位是 0x{bits:02X}，按无符号数读得 {bits}。"
    elif level == 1:
        value = bits.bit_count()
        checked = bin(check).count("1")
        stem += "所得结果中有多少个 1？"
        note = f"低 8 位是 {bits:08b}，共 {value} 个 1。"
    else:
        shift = rng.randint(1, 3)
        signed = int.from_bytes(bytes([bits]), "big", signed=True)
        value = (signed >> shift) & 255
        expanded = f"{check:08b}"
        checked = int(expanded[0] * shift + expanded[:-shift], 2)
        stem += f"将该位串按补码算术右移 {shift} 位，最终按无符号数读出是多少？"
        note = (f"运算结果截断后为 {bits:08b}，其补码真值为 {signed}。"
                f"复制符号位右移，得到 {value:08b}，无符号数为 {value}。")
    if level == 1:
        wrong = [n for n in (8-value, value+1, value-1, value+2, value-2) if 1 <= n <= 7]
        high, low = (bits >> 4).bit_count(), (bits & 15).bit_count()

        def reason(count):
            if count == high + low:
                return f"高、低四位分别含 {high}、{low} 个 1，合计吻合。"
            if count < high:
                return f"仅高四位就有 {high} 个 1，已超过此项。"
            return f"扣去高四位的 {high} 个，低四位需有 {count-high} 个 1，实际有 {low} 个。"
    else:
        if level == 2:
            wrong = [bits >> shift, bits, (signed >> (shift+1)) & 255,
                     (signed >> (shift-1)) & 255, value ^ 1, value ^ 128]
        else:
            wrong = [value ^ 128, value ^ 1, (-value) & 255, 255-value]

        def reason(candidate):
            if candidate == value:
                return f"按位权还原，0x{candidate:02X} 与结果 {candidate:08b} 一致。"
            place = (candidate ^ value).bit_length() - 1
            return (f"其位串为 {candidate:08b}，权值 {1 << place} 的位"
                    f"应为 {(value >> place) & 1}，此项为 {(candidate >> place) & 1}。")
    return _choice(rng, "补码运算与截断", stem, value, checked, note, wrong, reason)


def _bus(rng, level):
    width = rng.choice((16, 32, 64))
    words = rng.choice((5, 7, 9, 11))
    payload = words * (width // 8) - rng.randint(1, width // 8 - 1)
    batch = rng.choice((3, 4)) if level else words
    setup = rng.choice((2, 3))
    cost = rng.choice((5, 10)) if level == 2 else 1
    stem = (f"数据总线宽 {width} 位，按顺序从对齐地址读 {payload} 字节，每拍传一个总线字，"
            f"不足一字也用一拍。每批最多连续读 {batch} 个字，每批传输前另占 {setup} 拍，"
            "按最大批量读完，各批不重叠。")
    batches = ceil(words / batch)
    value = (batches * setup + words) * cost
    left, ticks = payload, 0
    while left > 0:
        ticks += setup
        for _ in range(batch):
            if left <= 0:
                break
            left -= width // 8
            ticks += 1
    stem += f"每拍 {cost} ns，共需多少 ns？" if level == 2 else "共需多少拍？"
    note = (f"每字 {width // 8} 字节，共 {words} 拍数据。分 {batches} 批，"
            f"加上 {batches * setup} 拍启动开销，共 {ticks} 拍。")
    if level == 2:
        note += f"总时间为 {ticks} × {cost} = {value} ns。"
    def reason(amount):
        overhead = amount // cost - words
        if overhead == 0:
            return "全用于传数据，未留每批启动所需的时间。"
        if overhead == batches * setup:
            return f"扣除 {words} 拍数据，正好留出 {batches} × {setup} 拍启动。"
        status = "不足" if overhead < batches * setup else "超过"
        return f"扣除数据传输余 {overhead} 拍，{status}规定的 {batches*setup} 拍启动时间。"

    return _choice(rng, "总线突发传输", stem, value, ticks * cost, note,
                   [words * cost, (ticks - 1) * cost, (ticks + setup) * cost], reason)


def _banker(rng, level):
    names = "甲乙丙丁"
    owned = rng.sample(range(1, 8), 4)
    free = rng.randint(2, 5)
    need = [rng.randint(1, free + sum(owned) - n) for n in owned]
    need[0] = rng.randint(1, free)
    need[1] = rng.randint(1, free + owned[0])
    stem = (f"系统只有一类资源，当前可用 {free} 个。甲、乙、丙、丁依次持有 {_join(owned)} 个，"
            f"依次还需 {_join(need)} 个才能完成，完成后释放全部资源。")
    if level == 0:
        value = sum(n <= free for n in need)
        checked = len(list(filter(lambda n: n <= free, need)))
        stem += "单独判断各进程，每次都从当前状态出发。有几个进程能立即一次取得其余全部资源？"
        eligible = [names[i] for i, n in enumerate(need) if n <= free]
        note = f"剩余需求不超过 {free} 个的有{_join(eligible)}。"
        ordered = sorted(need)
        wrong = [1, 2, 3, 4]

        def reason(total):
            if total < value:
                return f"按需求升序，第 {total+1} 个也只需 {ordered[total]} 个，可满足。"
            if total > value:
                return f"按需求升序，第 {total} 个需 {ordered[total-1]} 个，超出可用量。"
            if total == 4:
                return "四项需求均不超过可用量。"
            return f"符合条件者需求为 {_join(ordered[:total])}，其余均超出可用量。"
    else:
        if level == 2:
            req = min(free, need[3], rng.randint(1, 3))
            stem += f"试将 {req} 个资源分给丁。试分配后四进程均尚未完成，即便需求已满足也要列入序列。"
            need[3] -= req
            owned[3] += req
            free -= req
        stem += "按银行家算法，共有多少种不同的安全完成顺序？无安全顺序记为 0。"

        def count(rest, available):
            if not rest:
                return 1
            return sum(count(rest - {i}, available + owned[i]) for i in rest if need[i] <= available)

        value = count(set(range(4)), free)
        valid = [p for p in permutations(range(4)) if all(
            need[i] <= free + sum(owned[j] for j in p[:k]) for k, i in enumerate(p)
        )]
        checked = len(valid)
        starts = [sum(p[0] == i for p in valid) for i in range(4)]
        note = (f"安全检查初始可用 {free} 个，剩余需求为 {_join(need)}。"
                "每步满足需求后收回其原持有量。"
                f"按首进程甲、乙、丙、丁分组，安全序列分别有 {_join(starts)} 种。")
        if valid:
            note += "例如" + "、".join(names[k] for k in valid[0]) + "。"
        else:
            # 持续释放能完成的进程，直到所有余下进程均不满足。
            rest, available = set(range(4)), free
            while unlocked := {i for i in rest if need[i] <= available}:
                rest -= unlocked
                available += sum(owned[i] for i in unlocked)
            note += f"最多释放至可用 {available} 个，仍无法满足{_join(names[i] for i in sorted(rest))}。"

        # 采用同一状态下换一个初始可用量的计数，保留可从四进程排列推得的量级。
        scenarios = {}
        lower = max(0, max(n + held for n, held in zip(need, owned)) - sum(owned))
        for available in sorted(range(lower, max(need) + 1), key=lambda v: abs(v-free)):
            if available != free:
                count_at = count(set(range(4)), available)
                scenarios.setdefault(count_at, available)
                if len(scenarios.keys() - {value}) >= 3:
                    break
        wrong = [*scenarios, 6, 12, 18, 24]

        def reason(total):
            if total == value:
                return f"各组首进程不同，互不重叠，{' + '.join(map(str, starts))} = {value}。"
            if total in scenarios:
                return f"其余条件相同、可用量为 {scenarios[total]} 个时可得此数，本题起点为 {free} 个。"
            if total > value:
                return f"四组已穷尽，仍须多出 {total-value} 种才能达到此数。"
            return f"四组按首进程互斥，此数比各组之和少 {value-total} 种。"
    return _choice(rng, "安全状态检查", stem, value, checked, note, wrong, reason)


def _replacement(rng, level):
    seq = rng.choices(range(6), k=12)
    seq[:4] = rng.sample(range(6), 4)
    faults, dirty, queue, writes = 0, set(), deque(), 0
    changed = {i for i in range(12) if rng.randrange(3)==0} if level==2 else set()
    if level == 2:
        changed.add(0)
    fault_at, write_at = [], []
    for i, p in enumerate(seq):
        if p not in queue:
            fault_at.append(i + 1)
            faults += 1
            if len(queue)==3:
                old=queue.popleft()
                writes += int(old in dirty)
                if old in dirty:
                    write_at.append(i + 1)
                dirty.discard(old)
            queue.append(p)
        if i in changed:
            dirty.add(p)
    slots, hand, loads, saves = [None]*3, 0, 0, 0
    for i, p in enumerate(seq):
        where=next((j for j,v in enumerate(slots) if v and v[0]==p), None)
        if where is None:
            loads+=1
            saves+=int(bool(slots[hand] and slots[hand][1]))
            slots[hand]=[p,False]
            where,hand=hand,(hand+1)%3
        if i in changed:
            slots[where][1]=True
    _check((faults,writes),(loads,saves))
    stem = "某进程有 3 个初始为空的页框，采用 FIFO 置换。访问顺序为 "
    stem += _join(str(p)+("写" if i in changed else "") for i,p in enumerate(seq)) + "。"
    if level==2:
        stem += "标写的操作修改页面，其余只读。每次缺页读盘一次，换出脏页另写盘一次，结束不清空。总读写盘次数是多少？"
    elif level==1:
        stem += "实际换出页面共多少次？不计首次填充空页框。"
    else:
        stem += "共缺页几次？"
    value = faults + writes - (3 if level==1 else 0)
    note = f"仅缺页时推进置换指针。缺页发生在第 {_join(fault_at)} 次访问，共 {faults} 次。"
    if level == 2:
        note += f"第 {_join(write_at)} 次访问还要写回脏页。"
        low, high = 5, 12 + min(9, len(changed))
    else:
        low, high = (1, 9) if level == 1 else (4, 12)
    wrong = [n for n in (value-1, value+1, faults, faults-3, value-2, value+2, value-3, value+3)
             if low <= n <= high]

    def reason(total):
        if level == 2:
            if total < faults:
                return f"仅缺页读盘就比此数多 {faults-total} 次，尚未计写回。"
            extra = total - faults
            if extra == writes:
                return f"{faults} 次读盘加 {writes} 次脏页写回，不计结束时驻留页。"
            return f"扣除读盘后相当于写回 {extra} 次，实际换出脏页 {writes} 次。"
        if level == 1:
            if total == value:
                return f"前 3 次填空框，余下 {faults} - 3 次才置换。"
            return f"加 3 次初装应缺页 {total+3} 次，与访问记录不符。"
        if total < faults:
            return f"第 {fault_at[total]} 次访问已发生第 {total+1} 次缺页。"
        if total > faults:
            return f"这要求命中 {len(seq)-total} 次，实际命中 {len(seq)-faults} 次。"
        return f"首次填入 3 个空框也算缺页，再加 {faults-3} 次置换。"

    return _choice(rng, "FIFO 与脏页写回", stem, value, loads+saves-(3 if level==1 else 0),
                   note, wrong, reason)


def _bandwidth(rng, level):
    rate = rng.choice((8, 12, 16, 20, 25))
    delay = rng.randint(3, 12)
    size = rng.choice((500, 750, 1000, 1250))
    stem = (f"链路速率 {rate} Mbit/s（按十进制），单向传播时延 {delay} ms，"
            f"每帧 {size} 字节。")
    unit = size * 8
    inflight = rate * delay * 1000
    if level == 0:
        value = inflight // 8
        other = rate * 125 * delay
        stem += "连续发送时，单向传播中的比特换算为多少字节？"
        detail = f"{rate} × {delay} × 1000 / 8 = {value} 字节。"
    else:
        processing = rng.randint(2, 6) if level == 2 else 0
        stem += (f"接收方每成功收完一帧再经 {processing} ms 发回确认，确认发送耗时忽略，"
                 "确认可并行处理，返回传播时延相同。确认到达即释放窗口，无差错且帧连续发送，"
                 "使发送方不停顿的最小窗口为多少帧？")
        value = ceil(1 + (2 * inflight + processing * rate * 1000) / unit)
        target = unit + (2 * delay + processing) * rate * 1000
        other = next(i for i in range(1, target // unit + 2) if i * unit >= target)
        detail = (f"首个确认返回需一帧发送时间和 {2*delay+processing} ms。"
                  f"折算为 {target} 比特的发送时间，除以每帧 {unit} 比特后向上取整得 {value}。")
    if level == 0:
        wrong = [inflight, inflight // 4, rate * delay * 128]

        def reason(amount):
            if amount == value:
                return f"换回比特为 {8*amount}，等于单向在途量。"
            if amount == inflight:
                return "此数以比特计，换为字节还须除以 8。"
            if amount == inflight // 4:
                return f"{amount*8} 比特对应 {2*delay} ms，已含往返两程。"
            return f"这要求每毫秒发送 {rate*1024} 比特，按十进制应发 {rate*1000} 比特。"
    else:
        wrong = [value-1, value+1, 1 + ceil(inflight / unit), value+2]

        def reason(window):
            if window * unit < target:
                return f"发完 {window*unit} 比特就用尽窗口，距确认返回还差 {target-window*unit} 比特的发送时间。"
            if (window-1)*unit >= target:
                return f"减一帧仍能连续发 {(window-1)*unit} 比特，已覆盖确认返回时间。"
            return f"{(window-1)*unit} < {target} ≤ {window*unit}，恰好首次覆盖。"

    return _choice(rng, "带宽时延积与发送窗口", stem, value, other, detail, wrong, reason)


def _subnet(rng, level):
    from ipaddress import IPv4Network

    third = rng.randrange(1, 220)
    power = rng.randint(3, 6)
    capacity=1 << power
    start=rng.randrange(1,256//capacity)*capacity
    host=start+rng.randint(1,capacity-2)
    hosts=capacity-2-rng.randrange(0,capacity//4)
    subnet=IPv4Network(f"10.10.{third}.{host}/{32-power}",strict=False)
    if level==0:
        stem=f"某 IPv4 单播子网前缀长度为 {32-power}，排除网络地址和广播地址，可分配多少个主机地址？"
        value, other=capacity-2,len(list(subnet.hosts()))
        detail=f"主机部分有 {power} 位，去掉两个保留地址后可用 {value} 个。"
    else:
        constraint=(f"使用 /{32-power} 掩码" if level==1 else
                    f"子网至少容纳 {hosts} 个可用主机地址，并选择满足需求的最长前缀，排除网络地址和广播地址")
        stem=f"IPv4 主机地址为 10.10.{third}.{host}，{constraint}。该子网的广播地址最后一段十进制值是多少？"
        value,other=start+capacity-1,int(subnet.broadcast_address)&255
        detail=(f"地址块大小为 {capacity}，前缀为 /{32-power}。"
                f"块起点的末段是 {start}，最后一个地址末段为 {value}。")
        if level==2:
            _check(power,(hosts+1).bit_length())
    if level == 0:
        wrong = [capacity, capacity-1, capacity//2-2]

        def reason(hosts):
            if hosts == capacity:
                return "这是整个地址块的大小，包含两个保留地址。"
            if hosts == capacity-1:
                return "只扣除了一个地址，网络和广播各占一个。"
            bits = (hosts + 2).bit_length() - 1
            if bits != power:
                return f"加两个保留地址后仅有 {hosts+2} 个地址，对应 /{32-bits}。"
            return f"{hosts} 加两个保留地址正好填满 {capacity} 个地址。"
    else:
        wrong = [value-1, value-capacity, (value+capacity) % 256]

        def reason(last):
            if last == value:
                return f"末 {power} 位均为 1，且仍在从 {start} 开始的地址块内。"
            if last == value-1:
                return "末位为 0，这是本块最后一个可用主机地址。"
            return f"这是末段从 {last-capacity+1} 开始的另一地址块的广播地址。"
    return _choice(rng, "IPv4 子网划分", stem, value, other, detail, wrong, reason)


def _paths(edges):
    paths=[]
    def walk(route, cost):
        if route[-1]=="F":
            paths.append((cost,route))
            return
        for edge,w in edges.items():
            if route[-1] in edge:
                nxt=edge.replace(route[-1],"")
                if nxt not in route:
                    walk(route+nxt,cost+w)
    walk("A",0)
    paths.sort()
    # 独立使用 Bellman-Ford 逐轮松弛。
    dist={v:10000 for v in "ABCDEF"}
    dist["A"]=0
    for _ in range(5):
        for (u,v),w in edges.items():
            dist[u]=min(dist[u],dist[v]+w)
            dist[v]=min(dist[v],dist[u]+w)
    _check(paths[0][0],dist["F"])
    if paths[0][0] == paths[1][0]:
        return None
    return (*paths[0], [dist[v] for v in "BCDEF"])


def _mst(edges):
    groups={v:v for v in "ABCDEF"}
    picked=[]
    for edge in sorted(edges,key=edges.get):
        a,b=(groups[v] for v in edge)
        if a!=b:
            picked.append(edge)
            groups={v:(a if g==b else g) for v,g in groups.items()}
    _check(len(picked),5)
    # 用 Prim 从 F 出发另求最小生成树，各边权互异时边集应一致。
    reached,prim={"F"},set()
    while len(reached)<6:
        link=min((e for e in edges if len(set(e)&reached)==1),key=edges.get)
        reached.update(link)
        prim.add(link)
    _check(set(picked),prim)
    return sum(edges[e] for e in picked),picked


def _graph(rng, level):
    names="AB AC BC BD CD CE DE DF EF".split()
    for _ in range(128):
        edges=dict(zip(names,rng.sample(range(2,20),len(names))))
        path=_paths(edges)
        if not path:
            continue
        distance, route, distances = path
        tree,chosen=_mst(edges)
        common=[e for e in chosen if e in route or e[::-1] in route]
        if not common:
            continue
        removed=rng.choice(common)
        changed={e:w for e,w in edges.items() if e!=removed}
        after=_paths(changed)
        if after:
            break
    else:
        raise ValueError("未找到具有唯一最短路的图。")
    desc="，".join(f"{e}={v}" for e,v in edges.items())
    stem=("某园区有 A 至 F 六个站点，连线无向，权值为正整数，只存在下列边。\n"
          f"边与权值：{desc}。\n")
    path_text="-".join(route)
    detail = (f"从 A 求最短路，到 B、C、D、E、F 的距离依次为 {_join(distances)}。"
              f"回溯到 F 的最短路径为 {path_text}，长度 {distance}。")
    tree_text=_join(chosen)
    tree_note=f"从小到大考察边，跳过成环边，依次取 {tree_text}，权值和为 {tree}。"
    if level==0:
        total=sum(edges.values())
        _check(total,sum(sum(w for e,w in edges.items() if u in e) for u in "ABCDEF")//2)
        vertex = rng.choice("ABCDEF")
        adjacent = [v for v in "ABCDEF" if "".join(sorted((v, vertex))) in edges]
        incident = [edge for edge in edges if vertex in edge]
        _check(len(adjacent), len(incident))
        stem+=(f"（1）列出 {vertex} 的邻接点并给出度数。（3 分）\n"
               "（2）若每条边只计一次，求所有边的权值之和。（4 分）\n"
               "（3）求 A 到 F 的最短路径及距离，写出计算依据。（6 分）")
        ans=f"（1）{_join(adjacent)}，度为 {len(adjacent)}。\n（2）{total}。\n（3）{path_text}，距离 {distance}。"
        reason=(f"（1）与 {vertex} 相连的边为 {_join(incident)}，邻接点 2 分，度数 1 分。\n"
                f"（2）全部九条边各加一次，列式 2 分，结果 {total} 得 2 分。\n"
                f"（3）从 A 逐步选择暂定距离最小的顶点并松弛邻边，过程 2 分。{detail}路径、距离各 2 分。")
    elif level==1 and rng.choice((True,False)):
        saving=sum(edges.values())-tree
        stem+=("（1）只保留使各点连通的最低总权值边集，列出边和总权值。（6 分）\n"
               "（2）与保留全部连线相比，节省多少权值？（2 分）\n"
               "（3）仍使用完整图，求 A 到 F 的最短路径与距离。（5 分）")
        ans=f"（1）{tree_text}，总权值 {tree}。\n（2）{saving}。\n（3）{path_text}，距离 {distance}。"
        reason=(f"（1）{tree_note}选边 4 分，权值 2 分。\n"
                f"（2）原图总权值 {sum(edges.values())} 减去 {tree} 得 {saving}，列式与结果各 1 分。\n"
                f"（3）对原图做最短路松弛。{detail}路径 3 分，距离 2 分。")
    else:
        new_distance, new_route, _ = after
        new_tree,new_edges=_mst(changed)
        stem+=("（1）求原图一棵最小生成树并给出总权值。（4 分）\n"
               "（2）求原图从 A 到 F 的最短路径和距离。（4 分）\n"
               f"（3）若边 {removed} 断开，")
        ans=f"（1）{tree_text}，总权值 {tree}。\n（2）{path_text}，距离 {distance}。\n"
        reason=f"（1）{tree_note}边集 3 分，总权值 1 分。\n（2）{detail}路径和距离各 2 分。\n"
        if level==1:
            stem+="求新的 A 到 F 最短路径和距离。（5 分）"
            ans+=f"（3）{'-'.join(new_route)}，距离 {new_distance}。"
            reason+=f"（3）删除 {removed} 后重新松弛，最短路为 {'-'.join(new_route)}（3 分），距离 {new_distance}（2 分）。"
        else:
            stem+="最小生成树总权值与 A 到 F 最短距离各增加多少？给出新树和路径。（5 分）"
            ans+=(f"（3）分别增加 {new_tree-tree}、{new_distance-distance}。"
                  f"新树为 {_join(new_edges)}，最短路为 {'-'.join(new_route)}。")
            reason+=(f"（3）失效边从候选中去掉。新树 {_join(new_edges)} 的权值为 {new_tree}（2 分）。"
                     f"新路 {'-'.join(new_route)} 长 {new_distance}（2 分），分别减原值求增量（1 分）。")
    return _written("无向带权图",stem,ans,reason)


def _stack(rng, level):
    # 只产生合法出栈序列。对每个待弹元素，最迟在此时装入它之前尚未入栈的全部元素。
    n = 5 + level
    height = rng.randint(2, n - 1)
    incoming = list("ABCDEFG"[:n])
    first = 0 if level == 0 else rng.randint(1, min(height - 1, n - height))
    stack = incoming[:height - 1]
    order = [stack.pop() for _ in range(first)]
    stack.extend(incoming[height - 1:height + first])
    for letter in incoming[height + first:]:
        for _ in range(rng.randint(1, len(stack))):
            order.append(stack.pop())
        stack.append(letter)
    order.extend(reversed(stack))
    peak = max(incoming.index(letter) + 1 - i for i, letter in enumerate(order))
    def reason(limit):
        if limit < peak:
            return f"弹出 {order[first]} 前还差 {peak-limit} 个栈位，无法按序出栈。"
        if limit > peak:
            return f"按上述即时弹出策略，始终至少空 {limit-peak} 个栈位。"
        return "既能达到必须容纳的峰值，又可按要求完成全部出栈。"

    return _choice(
        rng, "栈的最小容量",
        f"元素 {_join(incoming)} 依次进入同一初始空栈，入栈与出栈可交错，每个元素恰好入栈和出栈各一次。"
        f"若出栈顺序要求为 {_join(order)}，栈的最小容量是几个元素？",
        peak, height,
        f"弹出 {order[first]} 前至少已有 {height + first} 个元素进栈，只有 {first} 个已弹出，"
        f"此时栈深至少为 {height}。遇到目标元素就立即弹出，整个过程的最大栈深正好是 {peak}。",
        sorted(range(2, n+1), key=lambda k: abs(k-peak)), reason,
    )


def _route(rng, level):
    from ipaddress import IPv4Address, IPv4Network

    # 对表中可能出现的最窄前缀 /29 也避开网络地址和广播地址。
    destination = rng.choice([v for v in range(1, 255) if v % 8 not in (0, 7)])
    branches = rng.sample(range(1, 5), 4)
    if level == 0:
        prefixes = [(0, 0), (0, 24), (destination & 192, 26), (destination & 240, 28)]
    elif level == 1:
        prefixes = [(0, 0), (0, 24), (destination & 192, 26), ((destination & 240) ^ 16, 28)]
    else:
        prefixes = [(0, 24), (destination & 224, 27), (destination & 224, 27),
                    ((destination & 248) ^ 8, 29)]
    costs = rng.sample(range(1, 16), 4)
    entries = [(k, p, c, b) for (k, p), c, b in zip(prefixes, costs, branches)]
    rng.shuffle(entries)
    target = IPv4Address(f"192.0.2.{destination}")
    table, matches, audit = [], [], []
    for network, width, cost, interface in entries:
        route = f"192.0.2.{network}/{width}" if width else "0.0.0.0/0"
        table.append(f"{route}（{cost}，{interface}）")
        if width == 0 or destination >> (32 - width) == network >> (32 - width):
            matches.append((-width, cost, interface))
        if target in IPv4Network(route):
            audit.append((IPv4Network(route).num_addresses, cost, interface))
    neg, metric, winner = min(matches)
    def reason(interface):
        network, width, cost, _ = next(e for e in entries if e[3] == interface)
        if width and not network <= destination < network + (1 << (32-width)):
            return f"此项末段范围 {network} 至 {network+(1 << (32-width))-1}，不含 {destination}。"
        if width < -neg:
            return f"/{width} 能匹配，但比 /{-neg} 短。"
        if cost > metric:
            return f"同为 /{width}，代价 {cost} 高于 {metric}。"
        return f"/{width} 是匹配的最长前缀，代价 {cost} 在该前缀下最低。"

    return _choice(
        rng, "最长前缀与路由选择",
        f"转发到 {target} 的分组。表项按前缀（代价，接口号）列出，"
        f"{_join(table)}。先选匹配前缀最长者，长度相同再选代价较小者。应从几号接口转发？",
        winner, min(audit)[2],
        f"匹配表项的最长前缀为 /{-neg}，不能先按代价选路。"
        f"在该长度下最小代价为 {metric}，故选 {winner} 号接口。",
        [1, 2, 3, 4], reason,
    )


def _hamming(rng, level):
    # 发送端用按组奇偶校验生成码字，接收端以组内 1 的数目重算综合症。
    parity = int(level == 2)
    parity_bits = (1, 2, 4, 8)
    code = [0] + [rng.randrange(2) for _ in range(12)]
    for bit in parity_bits:
        members = [i for i in range(1, 13) if i & bit and i != bit]
        code[bit] = (sum(code[i] for i in members) + parity) % 2
    error = rng.choice([i for i in range(1, 13) if i not in parity_bits] if not level else range(1, 13))
    code[error] ^= 1
    failed = [bit for bit in parity_bits
              if sum(code[i] for i in range(1, 13) if i & bit) % 2 != parity]
    rule = "奇" if parity else "偶"
    def reason(index):
        residual = [bit for bit in parity_bits if (bit in failed) != bool(index & bit)]
        if residual:
            return f"翻转第 {index} 位后，第 {_join(residual)} 组未通过{rule}校验。"
        return f"翻转第 {index} 位恰好修复全部失配组，四组均通过{rule}校验。"

    return _choice(
        rng, "海明码的校验组定位",
        f"接收的 12 位海明码为 {''.join(map(str, code[1:]))}，从左向右依次编号 1 至 12。"
        f"采用{rule}校验，校验位位于 1、2、4、8 号。每个校验组包含所有编号与该校验位编号"
        "按位与不为零的位置（含校验位）。已知恰有一位出错，出错的是几号位？",
        sum(failed), error,
        f"按{rule}校验检查，不通过的组编号为 {_join(failed)}。"
        f"组编号之和为 {sum(failed)}，这是从左起的位置，不能从右端倒数。",
        [13 - error, *failed, *[i for i in range(1, 13) if (i ^ error) in parity_bits],
         error % 12 + 1, (error + 1) % 12 + 1], reason,
    )


def _merge(rng, level):
    # 两段各自有序、存在相同关键字。记录编号用于区分稳定归并中的同值记录。
    n = 4 + level
    left = sorted(rng.sample(range(6, 29), n))
    right = sorted([rng.choice(left), *rng.sample(range(2, 20), n - 1)])
    records = [(x, chr(65 + i)) for i, x in enumerate(left + right)]
    i, j = 0, n
    stitched = []
    while i < n and j < 2 * n:
        if records[i][0] <= records[j][0]:
            stitched.append(records[i])
            i += 1
        else:
            stitched.append(records[j])
            j += 1
    comparisons = len(stitched)
    stitched.extend(records[i:n] + records[j:])
    expected = sorted(records, key=lambda item: item[0])
    _check(stitched, expected)
    # 最先耗尽的一段在最终序列中的最后一次出现恰好对应最后一次比较。
    last = [max(k for k, (_, name) in enumerate(expected, 1) if name in names)
            for names in (set(chr(65+i) for i in range(n)), set(chr(65+n+i) for i in range(n)))]
    _check(comparisons, min(last))
    labels = _join(name for _, name in stitched)
    first = _join(f"{name}={x}" for x, name in records[:n])
    second = _join(f"{name}={x}" for x, name in records[n:])
    stem = (
        "原表先放左段，再放右段。字母是记录编号，等号后是关键字。\n"
        f"左段 {first}。\n右段 {second}。\n"
        "两段已经各自升序，采用稳定的两路归并。每次只比较两个段首的关键字，"
        "输出其中一个记录，某段用尽后直接复制另一段剩余记录。\n"
        "（1）写出结果中的记录编号顺序。（3 分）\n"
        "（2）共比较多少次关键字？最先耗尽哪一段？（3 分）\n"
    )
    exhausted = "左段" if i == n else "右段"
    ans = f"（1）{labels}。\n（2）{comparisons} 次，{exhausted}。\n"
    reason = (f"（1）按关键字升序（2 分），相等时先取左段，保持原相对顺序（1 分）。\n"
              f"（2）输出 {stitched[comparisons-1][1]} 后{exhausted}用尽（1 分）。"
              f"最后 {2*n-comparisons} 条记录直接复制，故比较 {comparisons} 次（2 分）。\n")
    if level == 0:
        common = next(x for x in left if x in right)
        names = [name for x, name in records if x == common]
        _check(names, [name for x, name in expected if x == common])
        stem += (f"（3）若每次相等改为优先取右段，关键字为 {common} 的记录顺序如何？"
                 "该算法是否稳定？说明理由。（4 分）")
        changed = _join(names[1:] + names[:1])
        ans += f"（3）{changed}，不稳定。"
        reason += (f"（3）原相对次序为 {_join(names)}，改后为 {changed}（2 分）。"
                   "同键记录跨段时相对次序改变，所以不稳定（2 分）。")
    else:
        factor = 1 if level == 1 else 2
        inequality = "x > y" if level == 1 else "x > 2y"
        count, contributions = 0, []
        for x in left:
            while count < n and x > factor * right[count]:
                count += 1
            contributions.append(count)
        pairs = sum(contributions)
        _check(pairs, sum(x > factor * y for x in left for y in right))
        stem += (f"（3）从原左段选一条记录、原右段选一条记录，关键字分别为 x 和 y。"
                 f"满足 {inequality} 的记录对有几对？说明如何在线性时间内计数。（4 分）")
        ans += f"（3）{pairs} 对。"
        reason += (f"（3）依次取左段关键字，右指针越过满足 {inequality} 的前缀，等号不计。"
                   "左段递增使右指针无需后退，各扫一遍即可（2 分）。"
                   f"各自贡献 {_join(contributions)}，共 {pairs} 对（2 分）。")
    return _written("稳定归并与跨段计数", stem, ans, reason)


def _execution_times(order, forwarding):
    # 用 EX 的最早进入周期计算。再按周期模拟 ID 阶段等待的行为复核。
    needs = {"C": "A", "D": "B", "E": "CD"}
    times = {}
    cycle = 3
    for task in order:
        for source in needs.get(task, ""):
            gap = (2 if source in "AB" else 1) if forwarding else 3
            cycle = max(cycle, times[source] + gap)
        times[task] = cycle
        cycle += 1
    ready, audit, index = {}, {}, 0
    for decode in range(2, 48):
        task = order[index]
        if all(ready[x] <= decode for x in needs.get(task, "")):
            audit[task] = decode + 1
            ready[task] = decode + ((2 if task in "AB" else 1) if forwarding else 3)
            index += 1
            if index == len(order):
                break
    _check(times, audit)
    return list(times.values())


def _pipeline(rng, level):
    # 两条独立装入指令各有一个消费者，E 使用两个消费者的结果。
    left, right = rng.sample(["AC", "BD"], 2)
    order = left + right + "E"
    gap = rng.choice([0, 1, 2])
    if gap:
        start = rng.randrange(2, 5)
        order = order[:start] + "FG"[:gap] + order[start:]
    order_text = _join(order)
    raw = _execution_times(order, False)
    bypass = _execution_times(order, True)
    stem = (
        "单发射处理器有取指、译码、执行、访存、写回五级，每级一周期。首条指令在周期 1 取指。"
        "严格按给定顺序执行，译码停顿时冻结取指，无其他冲突。"
        "译码读寄存器，写回可在同周期先写后读。\n"
        f"指令次序为 {order_text}。A、B 是独立装入指令，其余均为算术指令。"
        "C 只依赖 A，D 只依赖 B，E 依赖 C 和 D，除此没有依赖。\n"
        "（1）无转发时列出各指令进入执行级的周期号。（4 分）\n"
    )
    ans = f"（1）{_join(raw)}。\n"
    reason = ("（1）首条指令在周期 3 执行。写回时才可读，消费者进入执行级至少比生产者"
              "晚 3 个周期，还要比前一指令晚至少 1 个周期。约束 2 分，逐条排程 2 分。\n")
    total = raw[-1] + 2
    if level == 0:
        clock = rng.choice((2, 4, 5))
        stalls = total - len(order) - 4
        _check(stalls, sum(b-a-1 for a, b in zip(raw, raw[1:])))
        stem += ("（2）求总停顿数和末条指令写回的周期号。（4 分）\n"
                 f"（3）时钟周期为 {clock} ns，求实际总耗时和停顿增加的时间。（4 分）")
        ans += (f"（2）停顿 {stalls} 个周期，周期 {total} 写回。\n"
                f"（3）总耗时 {total*clock} ns，多用 {stalls*clock} ns。")
        reason += (f"（2）最后执行周期加 2 得 {total}（2 分），"
                   f"无停顿时需 {len(order)+4} 周期，相减为 {stalls}（2 分）。\n"
                   f"（3）分别以 {total}、{stalls} 乘 {clock} ns，两个结果各 2 分。")
    else:
        stem += ("（2）采用转发时，装入结果在访存结束后可用，算术结果在执行结束后可用，"
                 "下一周期即可送入执行级，不必等写回。列出各指令进入执行级的周期号。（4 分）\n")
        ans += f"（2）{_join(bypass)}。\n"
        reason += ("（2）装入与其直接消费者的执行周期间隔至少为 2，"
                   "算术指令与消费者间隔至少为 1。约束 2 分，排程 2 分。\n")
        if level == 1:
            stem += "（3）分别求两种方案执行至末条写回的总周期数，并求节约的周期数。（4 分）"
            ans += f"（3）无转发 {total}，转发 {bypass[-1]+2}，节约 {raw[-1]-bypass[-1]} 个周期。"
            reason += ("（3）两排最后的执行周期各加 2（各 1 分），"
                       f"差为 {raw[-1]} - {bypass[-1]} = {raw[-1]-bypass[-1]} 个周期（2 分）。")
        else:
            best = "ABCDE" + "FG"[:gap]
            minimum = len(order) + 4
            _check(sorted(best), sorted(order))
            _check(_execution_times(best, True)[-1]+2, minimum)
            stem += ("（3）在转发条件下可重排指令，但必须保持所有数据依赖。"
                     "给出一种最快次序及其总周期数，说明为何不能更快。（4 分）")
            ans += f"（3）例如 {_join(best)}，总计 {minimum} 个周期。"
            reason += ("（3）两条装入先执行，两个直接消费者再依次执行，"
                       "消除紧邻装入造成的停顿（2 分，其他等效顺序也可）。"
                       f"单发射的下界为指令数 {len(order)} 加 4，恰好达到 {minimum} 周期（2 分）。")
    return _written("五级流水线的数据相关", stem, ans, reason)


def _rotation(arrivals, bursts, quantum, incoming_first):
    remaining = bursts.copy()
    waiting = deque([0])
    clock, next_job = 0, 1
    finish = [0] * len(bursts)
    order = []
    while waiting:
        job = waiting.popleft()
        duration = min(quantum, remaining[job])
        clock += duration
        remaining[job] -= duration
        order.append(job)
        while next_job < len(bursts) and arrivals[next_job] < clock:
            waiting.append(next_job)
            next_job += 1
        events = []
        if remaining[job]:
            events.append(job)
        else:
            finish[job] = clock
        if next_job < len(bursts) and arrivals[next_job] == clock:
            events.insert(0 if incoming_first else len(events), next_job)
            next_job += 1
        waiting.extend(events)

    # 独立按毫秒推进，按排队时刻和冲突规则决定下一个任务。
    left = bursts.copy()
    entered = [(t, int(not incoming_first)) for t in arrivals]
    audit = [0] * len(bursts)
    sequence = []
    current, consumed = 0, 0
    for time in range(sum(bursts)):
        if time == 0 or not left[current] or consumed == quantum:
            if time and left[current]:
                entered[current] = (time, int(incoming_first))
            current = min((j for j, n in enumerate(left) if n), key=entered.__getitem__)
            sequence.append(current)
            consumed = 0
        left[current] -= 1
        consumed += 1
        if not left[current]:
            audit[current] = time + 1
    _check((order, finish), (sequence, audit))
    return _join("甲乙丙"[i] for i in order), finish


def _round_robin(rng, level):
    quantum = rng.randint(2, 5)
    arrivals = [0, rng.randint(1, quantum-1), quantum]
    bursts = [rng.randint(quantum+1, 3*quantum), rng.randint(1, 2*quantum), rng.randint(1, quantum)]
    incoming_first = level == 0 or rng.choice((True, False))
    policy = "新到进程" if incoming_first else "用完时间片的进程"
    order, finish = _rotation(arrivals, bursts, quantum, incoming_first)
    wait = [f-a-b for f, a, b in zip(finish, arrivals, bursts)]
    stem = (
        f"单处理机采用时间片轮转，时间片为 {quantum} ms。甲、乙、丙的到达时刻依次为 "
        f"{_join(arrivals)} ms，所需运行时间依次为 {_join(bursts)} ms。"
        "进程进入就绪队列时排在队尾，运行期间没有阻塞，忽略切换开销。"
        f"新到进程与用完时间片但尚未完成的进程同时入队时，{policy}先入队。\n"
        "（1）写出调度顺序，连续两次选中同一进程也要分开列出。（3 分）\n"
        "（2）按甲、乙、丙的次序列出完成时刻。（2 分）\n"
    )
    ans = f"（1）{order}。\n（2）{_join(finish)} ms。\n"
    note = (f"（1）第一个时间片结束时乙已排队。随后{policy}先入队（1 分），"
            "再按队首依次调度（2 分）。\n"
            f"（2）每次运行时间取剩余时间与时间片的较小者。"
            f"各进程最后退出时刻为 {_join(finish)} ms（2 分）。\n")
    if level == 0:
        stem += "（3）求乙的周转时间与等待时间。（2 分）"
        turnaround = finish[1]-arrivals[1]
        ans += f"（3）周转 {turnaround} ms，等待 {wait[1]} ms。"
        note += (f"（3）完成减到达为 {turnaround} ms（1 分），"
                 f"再减运行时间 {bursts[1]} ms 得等待时间（1 分）。")
    elif level == 1:
        stem += "（3）求三个进程等待时间之和及丙从到达到首次开始运行的时长。（2 分）"
        start = quantum + min(quantum, bursts[1]) + (0 if incoming_first else min(quantum, bursts[0]-quantum))
        ans += f"（3）总等待 {sum(wait)} ms，丙首次等候 {start-quantum} ms。"
        note += (f"（3）完成减到达与运行时间，等待分别为 {_join(wait)} ms（1 分）。"
                 f"丙在 {start} ms 首次执行，减去到达时刻 {quantum} ms（1 分）。")
    else:
        alt, other = _rotation(arrivals, bursts, quantum, not incoming_first)
        delta = other[2] - finish[2]
        stem += "（3）只将同一时刻入队的先后规则反转，重新求丙的完成时刻及其等待时间的改变量（新值减原值）。（2 分）"
        ans += f"（3）丙在 {other[2]} ms 完成，等待时间改变量为 {delta} ms。"
        note += (f"（3）新次序为 {alt}，丙完成于 {other[2]} ms（1 分）。"
                 f"到达与运行时间不变，等待变化为 {other[2]} - {finish[2]} = {delta} ms（1 分）。")
    return _written("时间片轮转与入队次序", stem, ans, note)


def _arq(rng, level):
    bits = rng.randint(3 + int(level == 2), 5)
    modulus = 1 << bits
    count = rng.randint(6 if level == 2 else 4, min(8, modulus//2))
    start = rng.randrange(modulus-count+1) if level == 0 else modulus - rng.randint(1, count-1)
    seq = [(start+i) % modulus for i in range(count)]
    lost = sorted(rng.sample(range(1, count-1), 2 if level == 2 else 1))
    dropped = [seq[i] for i in lost]
    received = [s for s in seq if s not in dropped]
    # GBN 仅接受所期望的帧。SR 的窗口覆盖原批次，接收但暂不交付缺口以后的帧。
    expect, acks, buffer = start, [], set()
    for s in received:
        if s == expect:
            expect = (expect + 1) % modulus
        else:
            buffer.add(s)
        acks.append((expect-1) % modulus)
    retry = seq[lost[0]:]
    waiting = [s for s in seq if s in buffer]
    _check(acks, seq[:lost[0]] + [seq[lost[0]-1]]*(len(received)-lost[0]))
    _check(retry, [(expect+i) % modulus for i in range((start+count-expect) % modulus)])
    _check(waiting, [s for s in retry if s not in dropped])
    _check(dropped, [s for s in seq if s not in received])
    stem = (
        f"帧序号占 {bits} 位，从 0 起循环编号。发送方从序号 {start} 开始，"
        f"首轮连续发送 {count} 帧，此后无新数据。序号为 {_join(dropped)} 的帧在首轮丢失，其他帧按发送顺序到达。"
        "两协议的发送窗口和 SR 的接收窗口均等于本批帧数，GBN 只接收当前期望帧。接收方初始期待首帧。"
        "ACK 使用已收到帧的序号。GBN 收到失序帧时丢弃并重复确认最近按序收到的帧。"
        "SR 分别确认并缓存失序帧。丢失帧不产生 ACK。首次重传前所有首轮 ACK 均按序到达，不考虑提前重传。\n"
        "（1）按发送顺序写出首轮所有帧的序号。（2 分）\n"
        "（2）写出首轮 GBN 的 ACK 序列（含重复项）和首次超时应重传的序号。（3 分）\n"
        "（3）写出首轮 SR 的 ACK 序列、重传前缓存但未交付的序号及需要重传的序号。按原发送顺序列出。（4 分）"
    )
    ans = (f"（1）{_join(seq)}。\n（2）确认 {_join(acks)}，重传 {_join(retry)}。\n"
           f"（3）确认 {_join(received)}，缓存 {_join(waiting)}，重传 {_join(dropped)}。")
    note = (f"（1）序号空间为 {modulus}，从 {start} 开始逐个加 1 并取模（2 分）。\n"
            f"（2）序号 {retry[0]} 未到，之后的到达帧都重复确认 {seq[lost[0]-1]}（2 分）。"
            "从第一个未确认帧起全部重传（1 分）。\n"
            "（3）SR 对每个收到的帧单独确认（1 分）。第一个缺口之后已到的帧都暂存（2 分），"
            "发送方只重传未被确认的帧（1 分）。")
    return _written("GBN 与 SR 的确认和重传", stem, ans, note)


def _written(topic, question, answer, reason):
    return dict(topic=topic, question=question, answer=answer, explanation="评分参考\n"+reason)


def _processor(rng, level):
    a,b,c=rng.sample(range(8,19),3)
    m,p=rng.randint(1,4),rng.randint(2,5)
    miss=rng.randint(7,12)
    branch=rng.choice((2,3))
    count=a+b+c
    base=a+2*b+3*c
    cycles=base+m*miss+p*branch
    # 逐条重放指令，令前 m 条访存与前 p 条分支分别发生额外开销。
    trace=[1]*a+[2+(miss if i<m else 0) for i in range(b)]+[3+(branch if i<p else 0) for i in range(c)]
    _check((count,cycles),(len(trace),sum(trace)))
    tick=rng.choice((2,4,5))
    stem=(f"一段程序执行 {a} 条运算指令、{b} 条访存指令和 {c} 条分支指令，"
          f"基本耗时分别为 1、2、3 个时钟周期。周期长度为 {tick} ns。"
          f"其中 {m} 次访存未命中，各多用 {miss} 个周期，"
          f"{p} 次分支预测失败，各多用 {branch} 个周期。所有开销相加，不重叠。\n"
          "（1）求不含额外开销的总周期数。（3 分）\n"
          "（2）求实际总周期数及程序耗时。（4 分）\n")
    ans=f"（1）{base} 个周期。\n（2）{cycles} 个周期，耗时 {cycles*tick} ns。\n"
    note=(f"（1）{a} + 2 × {b} + 3 × {c} = {base}，列式 2 分，结果 1 分。\n"
          f"（2）未命中与分支损失分别为 {m*miss}、{p*branch} 个周期，合计 {cycles} 个周期（2 分），"
          f"乘以 {tick} 得 {cycles*tick} ns（2 分）。\n")
    if level==0:
        stem+="（3）若所有分支都预测正确，其他条件不变，求新耗时与节约时间。（4 分）"
        saved=p*branch*tick
        _check(cycles*tick-saved,(sum(trace[:a+b])+3*c)*tick)
        ans+=f"（3）耗时 {cycles*tick-saved} ns，节约 {saved} ns。"
        note+=f"（3）去掉分支损失 {p*branch} 个周期，节约 {saved} ns（2 分），原耗时减节约时间（2 分）。"
    elif level == 1 and rng.choice((True, False)):
        fraction = rng.choice((2, 3))
        peak = tick * fraction
        stem += (f"（3）另一实现以 {peak} ns 的时钟周期执行同样的功能。为了严格快于原实现，"
                 "总周期数最多是多少？（4 分）")
        limit = (cycles * tick - 1) // peak
        _check(limit, max(i for i in range(cycles + 1) if i * peak < cycles * tick))
        ans += f"（3）最多 {limit} 个周期。"
        note += (f"（3）设新周期数为 N，需满足 {peak} × N < {cycles*tick}（2 分）。"
                 f"取满足严格不等式的最大整数 {limit}（2 分）。")
    elif level==1:
        mode=rng.choice((True,False))
        loss=m*miss if mode else p*branch
        shift="访存未命中" if mode else "分支预测失败"
        stem+=f"（3）若完全消除{shift}的额外开销，其余条件不变，求平均每条指令的周期数，并给出精确分数。（4 分）"
        check=sum(trace[:a])+sum((2 if mode else trace[a+i]) for i in range(b))+sum(
              (trace[a+b+i] if mode else 3) for i in range(c))
        _check(cycles-loss,check)
        ans+=f"（3）{cycles-loss}/{count} 个周期。"
        note+=f"（3）新周期数 {cycles-loss}（2 分），除以执行指令数 {count}（2 分）。"
    else:
        stem+=("（3）方案甲消除访存未命中的额外开销，但周期长度增加 1 ns；"
               "方案乙消除分支预测失败的额外开销，周期长度不变。其余不变。"
               "求两方案的耗时并比较。（4 分）")
        x=(cycles-m*miss)*(tick+1)
        y=(cycles-p*branch)*tick
        _check((x,y),((a+2*b+sum(trace[a+b:]))*(tick+1),(sum(trace[:a+b])+3*c)*tick))
        best="甲更快" if x<y else "乙更快" if y<x else "耗时相等"
        ans+=f"（3）甲 {x} ns，乙 {y} ns，{best}。"
        note+=(f"（3）甲为 ({cycles} - {m*miss}) × {tick+1} = {x} ns（2 分），"
               f"乙为 ({cycles} - {p*branch}) × {tick} = {y} ns（1 分）。{best}（1 分）。")
    return _written("指令开销与性能权衡",stem,ans,note)


def _file(rng, level):
    size=rng.choice((1,2,4))
    direct=rng.randint(4,10)
    capacity=256*size
    group=rng.randint(1,4)
    entries=rng.randint(7,capacity-2)
    count=direct+capacity+group*capacity+entries
    blocks=group+3
    index=count-1
    # 用索引树逐个分配地址，记录每个数据块的索引读取路径。
    paths=[()] * direct + [("一级",)] * capacity
    while len(paths)<count:
        block=len(paths)
        paths.extend([("根",block)]*min(capacity,count-len(paths)))
    _check(blocks,len({b for path in paths for b in path}))
    stem=(f"某文件系统盘块大小 {size} KiB，块号占 4 字节，索引块只存块号。"
          f"索引结点有 {direct} 个直接地址、一个一次间接地址和一个二次间接地址，依次用满。"
          f"某无空洞文件恰占 {count} 个数据块。索引结点已在内存，其他缓存初始为空。"
          "读取一块需要一次磁盘访问，忽略预读，每个数据块只存于一处。\n"
          "（1）求每个索引块能存放的块号数和该文件实际占用的索引块数。（3 分）\n")
    ans=f"（1）{capacity} 个块号，{blocks} 个索引块。\n"
    note=(f"（1）每块可存 {size} × 1024 / 4 = {capacity} 个块号（1 分）。"
          f"一次间接占 1 块，二次间接还需 1 个根和 {group+1} 个下级块，共 {blocks} 块（2 分）。\n")
    if level==0:
        stem+="（2）只读取最后一个数据块，需要多少次磁盘访问？逐次说明用途。（4 分）"
        _check(len(paths[index])+1,3)
        ans+="（2）共 3 次。"
        note+="（2）末块属于二次间接范围（1 分），读根索引、下级索引和数据块各 1 次，各 1 分。"
    elif level == 1 and rng.choice((True, False)):
        first = rng.choice((direct - 1, direct))
        earlier = rng.choice((direct + capacity + rng.randint(0, capacity - 1), index - 1))
        selected = [first, earlier, index]
        accesses = len(selected) + len({b for i in selected for b in paths[i]})
        single = int(first >= direct)
        leaves = 1 if index - earlier == 1 else 2
        _check(accesses, 3 + single + 1 + leaves)
        stem += (f"（2）从 0 编号，依次读取第 {_join(selected)} 号数据块，"
                 "所有读入的索引块一直保留，求磁盘访问总次数。（4 分）")
        ans += f"（2）共 {accesses} 次。"
        note += (f"（2）第一个数据块需要读 {single} 个一次间接索引块（1 分）。"
                 f"其余两块共享二次间接根，涉及 {leaves} 个下级索引块（2 分）。"
                 f"加上 3 个数据块，共 {accesses} 次（1 分）。")
    else:
        span=entries+(rng.randint(1,5) if level==2 else rng.randint(-5,5))
        start=count-span
        reads=len({b for path in paths[start:] for b in path})+span
        visits=span+2+int(span>entries)
        _check(reads,visits)
        if level==1:
            stem+=f"（2）依次读出文件最后 {span} 个数据块，所有读入的索引块一直保留。求磁盘访问总次数。（4 分）"
            ans+=f"（2）共 {reads} 次。"
            note+=(f"（2）末个下级索引块覆盖 {entries} 个有效数据块。"
                   f"本次涉及 {visits-span-1} 个下级索引块和 1 个根（2 分），再读 {span} 个数据块得 {visits} 次（2 分）。")
        else:
            stem+=(f"（2）依次读取文件末尾 {span} 个数据块。比较两种缓存策略，写出各自的磁盘访问总次数。"
                   "策略甲保留所有读过的索引块，策略乙每读完一个数据块就清空索引块缓存。（4 分）")
            cold=3*span
            _check(cold,sum(1+len(path) for path in paths[start:]))
            ans+=f"（2）甲 {visits} 次，乙 {cold} 次。"
            note+=(f"（2）末个下级索引仅覆盖 {entries} 个有效数据块，故跨两个下级块。"
                   f"甲读取 1 个根、2 个下级块和 {span} 个数据块，共 {visits} 次（2 分）。"
                   f"乙每个数据块需访问 3 次，共 {cold} 次（2 分）。")
    return _written("多级文件索引与缓存",stem,ans,note)


def _split(fragments, mtu):
    result=[]
    limit=(mtu-20)//8*8
    for start,length in fragments:
        while length>mtu-20:
            result.append((start,limit))
            start+=limit
            length-=limit
        result.append((start,length))
    return result


def _verify_fragments(fragments, total, mtus):
    # 按原始负载逐个字节分配片号，独立保留每段链路上的旧分片边界。
    groups=[list(range(total))]
    for mtu in mtus:
        capacity=mtu-20
        out=[]
        for prev in groups:
            while len(prev)>capacity:
                n=capacity-capacity%8
                out.append(prev[:n])
                prev=prev[n:]
            out.append(prev)
        groups=out
    _check(fragments,[(g[0],len(g)) for g in groups])


def _ipv4(rng, level):
    mtu1=rng.choice((820,1020,1140,1500))
    mtu2=rng.choice((500,580,620))
    payload=rng.randint(2010,2610) if level else rng.randint(1500,1640)
    first=_split([(0,payload)],mtu1)
    _verify_fragments(first,payload,[mtu1])
    offsets=[start//8 for start,_ in first]
    stem=(f"一份 IPv4 数据报承载一份 UDP 数据报。应用数据 {payload-8} 字节，"
          f"UDP 首部 8 字节，原报和每片的 IP 首部均为 20 字节。第一条链路的 MTU 为 {mtu1} 字节。"
          "允许分片，按顺序每次尽可能多装数据，路由器不重组。片偏移以 8 字节为单位。\n"
          "（1）求原始 IP 数据报总长度及第一条链路的分片数。（3 分）\n"
          "（2）按顺序列出第一条链路上各片的片偏移字段值。（3 分）\n")
    ans=(f"（1）{payload+20} 字节，{len(first)} 片。\n（2）{_join(offsets)}。\n")
    note=(f"（1）IP 负载为 {payload} 字节，加首部后为 {payload+20}（1 分）。"
          f"每个非末片最多承载 {mtu1-20} 字节，向上取整为 {len(first)} 片（2 分）。\n"
          f"（2）各片起始位置为 {_join(start for start,_ in first)} 字节（2 分），分别除以 8（1 分）。\n")
    if level==0:
        stem+="（3）各片 IP 总长度之和比原 IP 数据报多多少字节？写出各片的 MF 位。（3 分）"
        extra=20*(len(first)-1)
        _check(extra,sum(n+20 for _,n in first)-payload-20)
        ans+=f"（3）多 {extra} 字节，MF 依次为 {_join([1]*(len(first)-1)+[0])}。"
        note+=f"（3）多 {len(first)-1} 个 IP 首部，共 {extra} 字节（2 分），仅最后一片 MF 为 0（1 分）。"
    else:
        second=_split(first,mtu2)
        _verify_fragments(second,payload,[mtu1,mtu2])
        stem+=f"（3）随后经过 MTU 为 {mtu2} 字节的链路。"
        if level==1 and rng.choice((True,False)):
            stem+="求新链路上的总片数及所有片的 IP 总长度之和。（3 分）"
            size=payload+20*len(second)
            _check(size,sum(length+20 for _,length in second))
            ans+=f"（3）共 {len(second)} 片，合计 {size} 字节。"
            note+=(f"（3）旧片分别变为 {_join(ceil(length/(mtu2-20)) for _,length in first)} 片（2 分），"
                   f"负载大小不变，再加 {20*len(second)} 字节首部（1 分）。")
        elif level==1:
            stem+="写出该链路上所有片的片偏移字段值。（3 分）"
            ans+=f"（3）{_join(start//8 for start,_ in second)}。"
            note+=f"（3）各旧片分开处理，每片最多携带 {mtu2-20} 字节（1 分）。按原始负载累计起点（1 分），除以 8（1 分）。"
        else:
            missing=len(second)-2
            start,length=second[missing]
            stem+=(f"若按偏移从小到大计数的第 {missing+1} 片丢失（从 1 开始），"
                   "求该片的片偏移、该片覆盖的原始应用数据字节编号范围（从 0 开始）及接收方能否交付完整 UDP 数据报。（3 分）")
            _check(length,len(range(start-8,start+length-8)))
            ans+=f"（3）偏移 {start//8}，应用数据编号 {start-8} 至 {start+length-9}，不能交付。"
            note+=(f"（3）按原分片边界继续划分，新片负载依次为 {_join(n for _,n in second)} 字节。"
                   f"丢失片起点 {start} 除以 8 得片偏移（1 分）。扣除 UDP 首部 8 字节，"
                   "末编号等于起始编号加长度再减 1（1 分）。缺片无法重组，不能交付（1 分）。")
    return _written("IPv4 分片与 UDP 负载",stem,ans,note)


def diversify(rows: list[dict], seed: int, difficulty: str) -> list[dict]:
    levels = {"basic": 0, "standard": 1, "challenge": 2}
    if difficulty not in levels or len(rows)!=47:
        raise ValueError("请选择有效难度，并使用完整的 408 原创卷。")
    output=[dict(r) for r in rows]
    assignments = {
        6: _project, 9: _hash, 13: _complement, 19: _bus,
        26: _banker, 27: _replacement, 34: _bandwidth, 39: _subnet,
        42: _graph, 43: _processor, 45: _file, 47: _ipv4,
    }
    # 同一组连续 16 个种子覆盖全部组合。第 42 题继续保留可绘制的无向图。
    for bit, (number, variant) in enumerate(((41, _merge), (44, _pipeline), (45, _round_robin), (47, _arq))):
        if seed & (1 << bit):
            assignments[number] = variant
    # 第 36、39 题原先会重复考广播地址。重传综合题出现时不再重复问滑动窗口。
    assignments[36] = _route
    if seed & 8:
        assignments[35] = _hamming
    if seed & 16:
        assignments[3] = _stack
    for number, fn in assignments.items():
        row=output[number-1]
        if row["number"]!=str(number) or row["kind"]!=("选择题" if number<=40 else "综合题"):
            raise ValueError("试卷顺序或题型与四科结构不符。")
        rng=Random(f"408-{seed}-{number}")
        row.update(fn(rng, levels[difficulty]))
    _check(len({item["question"] for item in output}),47)
    return output
