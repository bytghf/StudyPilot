"""408 纸笔模拟卷的数据结构部分。各题用两种途径核算，不读取任何个人题库。"""

from __future__ import annotations

from collections import deque
from functools import lru_cache
from itertools import combinations, groupby, permutations
from random import Random

from .exam_choice import build_choice


def _check(actual, reference) -> None:
    if actual != reference:
        raise ValueError("数据结构题独立验算不一致，已停止生成。")


def _values(seq) -> str:
    return "、".join(map(str, seq))


def _choice(rng, topic, stem, value, reference, explanation, *distractors):
    _check(value, reference)
    choices = [(number, why) for number, why in distractors if number >= 0]
    return build_choice(rng, topic, stem, value, explanation, *choices)


def _linear(rng):
    n = rng.randint(18, 48)
    pos = rng.randint(3, n - 4)
    size = rng.randint(2, 5)
    old = list(range(n))
    new = old[:pos - 1] + [None] * size + old[pos - 1:]
    moved = sum(new.index(x) != x for x in old)
    count = n - pos + 1
    yield _choice(
        rng, "线性表",
        f"顺序表有 {n} 条记录，尾部空间充足。一次性在原第 {pos} 条之前插入连续的 {size} 条新记录，"
        "插入后各条记录仍从原起址连续存放，保持原记录次序。最少有多少条原记录需要改变位置？",
        count, moved,
        f"原第 {pos} 条到表尾全部后移，每条只统计一次，共 {n} - {pos} + 1 = {count} 条。",
        (n - pos, f"只数了原第 {pos} 条之后的记录，该条自身也要后移。"),
        (pos - 1, f"这是插入点之前的记录数。这些记录可以留在原位。"),
        (count + 1, f"这会把第 {pos - 1} 条也计入，插入区间并不占用它的位置。"),
        (n, f"原表前 {pos - 1} 条记录都无需后移，不能按整表计数。"),
    )

    a, b, c, d, e = (rng.randint(2, 9) for _ in range(5))
    expr = f"{a} {b} {c} + * {d} {e} - +"
    stack = []
    for token in expr.split():
        if token.isnumeric():
            stack.append(int(token))
        else:
            right, left = stack.pop(), stack.pop()
            stack.append({"+": left + right, "-": left - right, "*": left * right}[token])
    value = a * (b + c) + (d - e)
    _check(len(stack), 1)
    yield _choice(
        rng, "栈和队列", f"用栈计算后缀表达式“{expr}”，各记号以空格分隔。结果是多少？",
        value, stack[0],
        f"先得到 {a} × ({b} + {c}) = {a * (b + c)}，再算 {d} - {e} = {d - e}，相加为 {value}。",
        (a * b + c + d - e, f"按 {a} × {b} + {c} 计算了前一段，但加号先取走栈顶的 {b} 和 {c}。"),
        (a * (b + c) - d + e, f"这个结果对应 {e} - {d}。减号先弹出的 {e} 是右操作数。"),
        (a * (b + c + d - e), f"把末尾的差也乘了 {a}。乘号出现时，{d} 和 {e} 还没有入栈。"),
        (a * (b + c) + d + e, f"最后两数按相加计算，题中的减号要求从 {d} 中减去 {e}。"),
        (b + c + d - e, f"这只是两部分和与差的相加，前一部分还应乘以 {a}。"),
        ((a + b + c) * (d + e), "乘号在后两个数入栈之前，不能将两组数的和直接相乘。"),
    )

    slots = rng.randint(12, 26)
    front = slots - rng.randint(2, 5)
    rear = rng.randint(2, slots - 9)
    remove = rng.randint(1, 3)
    add = rng.randint(2, 4)
    queue = deque()
    i = front
    while i != rear:
        queue.append(i)
        i = (i + 1) % slots
    for _ in range(remove):
        queue.popleft()
    queue.extend(range(add))
    initial = (rear - front) % slots
    size = initial + add - remove
    if not 0 < size < slots:
        raise ValueError("循环队列容量不足。")
    yield _choice(
        rng, "栈和队列",
        f"循环队列使用下标 0 至 {slots - 1}，空出一个位置区分满和空。队首下标为 {front}，"
        f"下次写入位置为 {rear}。先出队 {remove} 个再入队 {add} 个，最终有几个元素？",
        size, len(queue),
        f"初始长度为 ({rear} - {front} + {slots}) mod {slots} = {initial}，"
        f"操作后为 {initial} - {remove} + {add} = {size}。",
        (size + 1, "尾指针指向下一个待写位置，该位置尚无元素。"),
        (size - 1, "留空一格限制的是队列容量，求现有元素数时不应再减一。"),
        (slots - size, "这是空槽数，其中还包括区分队空和队满的保留位置。"),
        (initial + add, f"这是只计入队的结果，另有 {remove} 个元素已先出队。"),
        (initial - remove, f"这是出队后的中间状态，还未计入新加入的 {add} 个元素。"),
    )


def _optimal_cost(weights):
    """枚举根的两棵子树如何分配叶子，以最优子结构复核合并贪心。"""
    @lru_cache(None)
    def solve(indices):
        if len(indices) == 1:
            return 0
        extra = sum(weights[i] for i in indices)
        return extra + min(
            solve((indices[0], *subset)) + solve(tuple(i for i in indices[1:] if i not in subset))
            for k in range(len(indices) - 1)
            for subset in combinations(indices[1:], k)
        )

    return solve(tuple(range(len(weights))))


def _trees(rng):
    node = rng.randint(42, 127)
    levels = rng.randint(2, 4)
    q = deque([(1, [])])
    while q:
        current, path = q.popleft()
        if current == node:
            break
        q.extend((child, path + [current]) for child in (2 * current, 2 * current + 1))
    ancestor = node // 2 ** levels
    yield _choice(
        rng, "树",
        f"完全二叉树按从上到下、每层从左到右的顺序自 1 编号。"
        f"从第 {node} 号结点向根走 {levels} 条边，到达的结点编号是多少？",
        ancestor, path[-levels],
        f"每上移一层，编号除以 2 向下取整。所求为 {node} 整除 {2 ** levels}，得 {ancestor}。",
        (node // 2**(levels - 1), f"这是上移 {levels - 1} 层的位置，还要再取一次双亲。"),
        (ancestor // 2, f"这是上移 {levels + 1} 层的位置，超过题定的边数。"),
        (ancestor + 1, f"该编号的第 {levels} 层后代最小编号为 {(ancestor + 1) * 2**levels}，超过 {node}。"),
    )

    weights = rng.sample(range(2, 25), 5)
    pool = sorted(weights)
    merges = []
    while len(pool) > 1:
        cost = pool.pop(0) + pool.pop(0)
        merges.append(cost)
        pool = sorted([*pool, cost])
    yield _choice(
        rng, "树",
        f"五种符号在一段消息中分别出现 {_values(weights)} 次。采用二进制哈夫曼编码，"
        "不计码表，消息最少占多少比特？",
        sum(merges), _optimal_cost(weights),
        f"每次合并两个最小权值，新权值依次为 {_values(merges)}。"
        f"所有合并权值之和就是带权路径长度 {sum(merges)}。",
        (3 * sum(weights), "这是每个符号固定用三位的长度，变长编码在本例中能进一步缩短。"),
        (sum(merges) - merges[0], f"少了首次合并的权值 {merges[0]}。那次合并也让两个叶子各增加一层。"),
        (sum(merges) - merges[-1], "省略了根的合并权值。从根到其子树的第一步也要为每个符号编码一位。"),
    )


def _graphs(rng):
    ab, ac, bc, bd, cd, de, ce = [rng.randint(1, 10) for _ in range(7)]
    edges = {"AB": ab, "AC": ac, "BC": bc, "BD": bd, "CD": cd, "DE": de, "CE": ce}
    routes = ["ABDE", "ACDE", "ACE", "ABCDE", "ABCE"]
    lengths = [sum(edges[u + v] for u, v in zip(path, path[1:])) for path in routes]
    best = min(lengths)
    # 另一条计算路径只使用边表逐轮松弛，不使用预列的候选路径。
    dist = dict.fromkeys("ABCDE", 10**6)
    dist["A"] = 0
    for _ in range(4):
        for (u, v), cost in edges.items():
            dist[v] = min(dist[v], dist[u] + cost)
    paths = "，".join(f"{u} 到 {v} 为 {w}" for (u, v), w in edges.items())
    previous = routes[lengths.index(best)][-2]
    yield _choice(
        rng, "图", f"某有向图只有以下带权边：{paths}。从 A 到 E 的最短路径长度是多少？",
        best, dist["E"],
        f"按 {_values(routes)} 的顺序，路径长度依次为 {_values(lengths)}。最短长度为 {best}。",
        (dist[previous], f"这是抵达 {previous} 的最短距离。到 E 还需走权值为 {edges[previous+'E']} 的末边。"),
        *((length, f"路径 {routes[lengths.index(length)]} 需要此代价，比最短路径多 {length - best}。")
          for length in sorted(set(lengths)) if length > best),
        (max(lengths) + 1, "此值超过所有可行路径的长度，给定图没有可重复绕行的环。"),
        (edges["AB"], "这只到达了 B，还需继续经过 C 或 D 才能到 E。"),
    )

    groups = rng.sample(range(3, 9), 3)
    removed = sum(k * (k - 1) // 2 - (k - 1) for k in groups)
    redundant = set()
    for i, size in enumerate(groups):
        for u, v in combinations(range(size), 2):
            if u:
                redundant.add((i, u, v))
    yield _choice(
        rng, "图",
        f"无向图由三个互不相连的完全图组成，顶点数分别是 {_values(groups)}。"
        "若只删边并让每个原分量仍然连通，最多能删除多少条边？",
        removed, len(redundant),
        f"各分量保留一棵生成树即可。原有 {sum(k*(k-1)//2 for k in groups)} 条边，"
        f"至少留下 {sum(groups)-3} 条，所以可删 {removed} 条。",
        (sum(groups) - 3, "这是三棵生成树最少保留的边数，应从原图总边数中扣除它。"),
        (removed + 3, "这样总共比三棵生成树还少三条边，至少有一个分量会断开。"),
        (removed - 3, "各分量都可独立缩减成树，这个数比可删的环边总数少三条。"),
        (removed - 2, "三个分量无需彼此连通，不能按全图只剩一棵生成树来计数。"),
    )


def _search_sort(rng):
    frequencies = rng.sample(range(2, 18), 5)
    cost = sum(i * x for i, x in enumerate(sorted(frequencies, reverse=True), 1))
    reference = min(sum(i * x for i, x in enumerate(order, 1)) for order in permutations(frequencies))
    yield _choice(
        rng, "查找",
        f"五个不同关键字在一批成功查询中各被查到 {_values(frequencies)} 次。"
        "每次都从表首逐个比较至命中，查询前可重新排列一次。总比较次数最少是多少？",
        cost, reference,
        f"较常访问的元素应放在前面，交换任意逆序的频次对都可降低成本。"
        f"频次降序为 {_values(sorted(frequencies, reverse=True))}，依次乘以位置并求和得 {cost}。",
        (sum(frequencies) * 3, "这是把每次查询都按中间位置估算，频次不等时可通过调序减少开销。"),
        (cost - sum(frequencies), "只算命中前的失败比较，每次查询还要对命中项进行一次比较。"),
        (sum(i*x for i, x in enumerate(sorted(frequencies), 1)), "按频率从低到高排列会让高频项反复在表尾命中，开销最大。"),
    )

    keys = sorted(rng.sample(range(1, 97), 13))
    target = rng.choice(keys)
    lo, hi = 0, len(keys) - 1
    path = []
    while lo <= hi:
        mid = (lo + hi) // 2
        path.append(keys[mid])
        if target == keys[mid]:
            break
        if target < keys[mid]:
            hi = mid - 1
        else:
            lo = mid + 1

    def depths(data, level):
        if not data:
            return {}
        i = (len(data) - 1) // 2
        return {**depths(data[:i], level + 1), data[i]: level, **depths(data[i+1:], level + 1)}

    yield _choice(
        rng, "查找",
        f"升序表依次为 {_values(keys)}。闭区间折半查找时取中间下标的下整值。"
        f"查到 {target} 共检查多少个关键字（含命中项）？",
        len(path), depths(keys, 1)[target],
        f"从全表开始逐次舍弃不含目标的一侧，依次访问 {_values(path)}，共 {len(path)} 个关键字。",
        *((visits, f"第 {visits} 次访问的是 {path[visits - 1]}，还未命中 {target}。"
           if visits < len(path) else f"第 {len(path)} 步已命中 {target}，继续到第 {visits} 步没有必要。")
          for visits in range(1, 5) if visits != len(path)),
    )

    n, passes = rng.randint(29, 99), rng.randint(2, 4)
    runs = list(range(n))
    for _ in range(passes):
        runs = [runs[i] for i in range(0, len(runs), 2)]
    width = 2 ** passes
    count = (n + width - 1) // width
    yield _choice(
        rng, "排序",
        f"对 {n} 个元素做自底向上的二路归并排序，初始每个元素单独成段。"
        f"每趟相邻两段合并，若有落单段就保留。第 {passes} 趟结束后共有几段？",
        count, len(runs),
        f"经过 {passes} 趟，除最后一段外每段长 {width}，段数为 {n} 除以 {width} 向上取整，即 {count}。",
        (count - 1, f"这些段最多容纳 {(count - 1)*width} 个元素，无法覆盖全部数据。"),
        (count + 1, f"若有这么多段，前 {count} 段就应装满 {count*width} 个元素，没有元素可另成一段。"),
        ((n + width // 2 - 1) // (width // 2), f"这是第 {passes - 1} 趟后的段数，还需两两合并一趟。"),
    )

    data = rng.sample(range(10, 80), 7)
    inversions = sum(x > y for x, y in combinations(data, 2))
    copy = data[:]
    swaps = 0
    for end in range(len(copy) - 1, 0, -1):
        for i in range(end):
            if copy[i] > copy[i + 1]:
                copy[i], copy[i + 1] = copy[i + 1], copy[i]
                swaps += 1
    yield _choice(
        rng, "排序",
        f"序列 {_values(data)} 只允许交换相邻的两个元素。排成升序至少要交换多少次？",
        inversions, swaps,
        f"逐项统计右侧较小值，数量为 {_values(sum(y < x for y in data[i+1:]) for i, x in enumerate(data))}。"
        f"每次交换一对相邻逆序元素恰好消除一对，共需 {inversions} 次。",
        (inversions + 1, "多了一次交换，若每次只交换相邻逆序元素，可以更早排好。"),
        (inversions - 1, "一次相邻交换最多消除一对逆序，这些操作后仍至少留有一对逆序。"),
        (21 - inversions, "这是原序列中顺序正确的数对个数，升序排列需要消除的是逆序对。"),
        (inversions + 2, "额外交换某对相邻元素再换回来会多两步，不是最少次数。"),
    )


def _blocked_search(rng):
    count, width = rng.randint(3, 5), rng.randint(4, 6)
    blocks = [rng.sample(range(20 * i, 20 * i + 20, 2), width) for i in range(1, count + 1)]
    directory = [max(group) for group in blocks]
    b, pos = rng.randint(2, count), rng.randint(2, width)
    target = blocks[b - 1][pos - 1]
    miss = directory[b - 2] + 1

    def probes(key):
        checks = 0
        for i, upper in enumerate(directory):
            checks += 1
            if key <= upper:
                for item in blocks[i]:
                    checks += 1
                    if item == key:
                        return True, checks
                break
        return False, checks

    total = count * width * (count + width + 2) // 2
    _check(probes(target), (True, b + pos))
    _check(probes(miss), (False, b + width))
    _check(sum(probes(x)[1] for block in blocks for x in block), total)
    values = "；".join(f"第 {i} 块为 {_values(block)}" for i, block in enumerate(blocks, 1))
    question = (
        f"档案编号按范围分成 {count} 块，块内不要求有序。{values}。\n"
        "查找时从头扫描索引，找到首个最大值不小于目标的块，再从头逐个检查该块，"
        "命中即停。每检查一个索引项或数据项均计一次比较。\n"
        f"（1）写出各块最大值组成的索引，并给出查找 {target} 的比较次数。（3 分）\n"
        f"（2）查找 {miss} 时访问哪一块？给出查找结果与比较次数。（3 分）\n"
        "（3）每个存档编号各查找一次，共需多少次比较？列出计算过程。（4 分）"
    )
    answer = (
        f"（1）索引为 {_values(directory)}，共 {b + pos} 次。\n"
        f"（2）第 {b} 块，未找到，共 {b + width} 次。\n"
        f"（3）共 {total} 次。"
    )
    explanation = (
        f"（1）依次取各块最大值。目标位于第 {b} 块第 {pos} 项，比较 {b} + {pos} 次。"
        "索引正确 1 分，定位与次数各 1 分。\n"
        f"（2）目标刚超过上一块的上界，需比较 {b} 个索引项，再检查 {width} 条记录。"
        "定位、判定未命中、总次数各 1 分。\n"
        f"（3）索引比较 {width} × {count} × {count + 1} / 2 次，"
        f"块内比较 {count} × {width} × {width + 1} / 2 次，合计 {total} 次。"
        "两项推导各 2 分。"
    )
    return dict(kind="综合题", points=10, topic="查找", question=question,
                answer=answer, explanation=explanation)


def _compress(rng):
    limit = rng.choice((2, 3))
    repeats = [limit + 1] + [rng.randint(1, limit + 2) for _ in range(4)]
    array = [x for x, n in zip(sorted(rng.sample(range(10, 88), 5)), repeats) for _ in range(n)]
    work = array[:]
    write = moves = 0
    for read in range(len(work)):
        if write < limit or work[write - limit] != work[read]:
            if write != read:
                work[write] = work[read]
                moves += 1
            write += 1
    # 按原始位置分组，直接选取应保留的记录，独立检查长度、次序和移动次数。
    chosen = []
    for _, group in groupby(enumerate(array), key=lambda pair: pair[1]):
        chosen.extend(list(group)[:limit])
    _check(work[:write], [x for _, x in chosen])
    _check(moves, sum(old != new for new, (old, _) in enumerate(chosen)))
    question = (
        f"顺序表按编号非降序存储记录，现有编号依次为 {_values(array)}。"
        f"同编号的记录彼此可区分，每组至多保留最早出现的 {limit} 条。"
        "保留的记录按原次序紧靠表首，尾部不用清空。\n"
        "（1）写出处理后的编号序列及有效长度。（4 分）\n"
        "（2）设计一次扫描、常数辅助空间的原地算法，并说明为何不会覆盖未读记录。（6 分）\n"
        "（3）写回一条位置改变的记录算一次搬动。求本例最少搬动次数和一般情形下的时间复杂度。（3 分）"
    )
    answer = (
        f"（1）{_values(work[:write])}，长度 {write}。\n"
        f"（2）下标从 0 开始。写下标 w 初值为 0，读下标 r 从小到大扫描。若 w 小于 {limit}，"
        f"或已保留记录中下标 w - {limit} 处的编号与当前不同，则保留当前记录。"
        "仅当 w 小于 r 时把当前记录复制至 w 处。每保留一条就将 w 加一，最后以 w 为新长度。\n"
        f"（3）{moves} 次，时间复杂度 O(n)。"
    )
    explanation = (
        f"（1）各组原有 {_values(repeats)} 条，逐组取与 {limit} 的较小值。序列 3 分，长度 1 分。\n"
        f"（2）表有序，若倒数第 {limit} 条已保留记录与当前同号，就已达到本组限额。"
        "每读一条至多保留一条，写位置不会越过读位置。筛选条件 3 分，稳定写回 2 分，安全性 1 分。\n"
        f"（3）首组末条被舍弃，其后保留的 {write} - {limit} 条记录都须前移，"
        f"上述算法各搬一次，共 {moves} 次。扫描全表，每条只用常数时间。次数与理由 2 分，复杂度 1 分。"
    )
    return dict(kind="综合题", points=13, topic="线性表", question=question,
                answer=answer, explanation=explanation)


def build(seed: int) -> list[dict]:
    """返回 11 道单选和 2 道综合题，固定种子可复现。"""
    rng = Random(seed)
    result = [*_linear(rng), *_trees(rng), *_graphs(rng), *_search_sort(rng)]
    result.extend((_blocked_search(rng), _compress(rng)))
    _check((len(result), sum(item["points"] for item in result)), (13, 45))
    return result
