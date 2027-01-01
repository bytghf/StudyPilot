"""从最终题面核算四科变式，不依赖生成器的中间量。"""

from copy import deepcopy
from itertools import combinations, permutations
from math import ceil, log2
import re
import unittest

from deeptutor.services.practice.exam_variants import diversify
from deeptutor.services.practice.paper_compose import standard_408


CHOICES = [6, 9, 13, 19, 26, 27, 34, 39]
WRITTEN = [42, 43, 45, 47]
LEVELS = ("basic", "standard", "challenge")


def _numbers(text):
    return list(map(int, re.findall(r"\d+", text)))


def _objective(number, q, difficulty):
    values = _numbers(q)
    if number == 6:
        a, b, c, d, e, _, *extra = values
        base = max(a + d, max(b, a + c) + e)
        if extra:
            return max(0, a + c + extra[0] + e - base)
        return base - b - e if "推迟" in q else base
    if number == 9:
        size = values[0]
        keys = _numbers(q.split("依次插入 ")[1].split("。")[0])
        occupied = set()
        for key in keys:
            last = next((key+i) % size for i in range(size) if (key+i) % size not in occupied)
            occupied.add(last)
        if "查找" not in q:
            return last
        seek = values[-1]
        return next(i+1 for i in range(size) if (seek+i) % size not in occupied)
    if number == 13:
        x, y = [int(v, 16) for v in re.findall(r"0x[0-9A-F]+", q)]
        raw = (x + (-y if "减去" in q else y)) & 255
        if difficulty == "basic":
            return raw
        if difficulty == "standard":
            return bin(raw).count("1")
        shift = int(re.search(r"右移 (\d+) 位", q)[1])
        return ((raw - 256 if raw > 127 else raw) // (2**shift)) % 256
    if number == 19:
        width, payload, burst, setup, *clock = values
        words = ceil(8 * payload / width)
        return (words + setup * ceil(words / burst)) * (clock[0] if clock else 1)
    if number == 26:
        free, held, need = values[0], values[1:5], values[5:9]
        if difficulty == "basic":
            return sum(n <= free for n in need)
        if difficulty == "challenge":
            free -= values[9]
            held[-1] += values[9]
            need[-1] -= values[9]
        count = 0
        for sequence in permutations(range(4)):
            room = free
            for j in sequence:
                if need[j] > room:
                    break
                room += held[j]
            else:
                count += 1
        return count
    if number == 27:
        cache = {}
        writes = faults = 0
        for entry in q.split("访问顺序为 ")[1].split("。")[0].split("、"):
            key = entry[0]
            if key not in cache:
                faults += 1
                if len(cache) == 3:
                    writes += int(cache.pop(next(iter(cache))))
                cache[key] = False
            cache[key] |= "写" in entry
        return faults + writes - (3 if difficulty == "standard" else 0)
    if number == 34:
        rate, delay, size, *wait = values
        if not wait:
            return 125 * rate * delay
        bits = rate * 1000 * (delay * 2 + wait[0])
        return 1 + ceil(bits / (8 * size))
    if difficulty == "basic":
        return 2 ** (32 - values[-1]) - 2
    last, width = values[-2:]
    hostbits = (32 - width) if difficulty == "standard" else ceil(log2(width + 2))
    return last | (2**hostbits - 1)


def _graph_reference(edges):
    # 遍历所有 5 边连通子图，不采用出题程序的贪心选边。
    least = 10000
    for names in combinations(edges, 5):
        part = {"A"}
        for _ in range(5):
            for e in names:
                if not part.isdisjoint(e):
                    part.update(e)
        if len(part) == 6:
            least = min(least, sum(edges[e] for e in names))
    # Floyd 检查 A 到 F 的距离。
    nodes = "ABCDEF"
    dist = {(i, j): 0 if i == j else edges.get("".join(sorted((i, j))), 10000)
            for i in nodes for j in nodes}
    for k in nodes:
        for i in nodes:
            for j in nodes:
                dist[i, j] = min(dist[i, j], dist[i, k] + dist[k, j])
    return least, dist["A", "F"]


def _choice_value(case, question):
    _, *options = question["question"].splitlines()
    case.assertEqual([item[:3] for item in options], ["A. ", "B. ", "C. ", "D. "])
    values = [int(item[3:]) for item in options]
    case.assertEqual(len(set(values)), 4)
    return values["ABCD".index(question["answer"])]


def _stack_peak(stem):
    source, target = re.findall(r"([A-G](?:、[A-G]){3,})", stem)
    todo = source.split("、")[::-1]
    stored = []
    maximum = 0
    for label in target.split("、"):
        while not stored or stored[-1] != label:
            stored.append(todo.pop())
        maximum = max(maximum, len(stored))
        stored.pop()
    return maximum


def _corrected_bit(stem):
    # 尝试将各位单独取反。只有一个改法能使四个校验组全部满足约定。
    bits = re.search(r"[01]{12}", stem)[0]
    parity = 1 if "采用奇校验" in stem else 0
    candidates = []
    for changed in range(1, 13):
        packed = 0
        for i, bit in enumerate(bits, 1):
            if int(bit) ^ (i == changed):
                packed ^= i
        if packed == (15 if parity else 0):
            candidates.append(changed)
    return candidates


def _best_interface(stem):
    destination = int(re.search(r"转发到 192\.0\.2\.(\d+)", stem)[1])
    matches = []
    for start, prefix, cost, interface in re.findall(r"\.(\d+)/(\d+)（(\d+)，(\d+)）", stem):
        low = int(start)
        high = low + 2**(32-int(prefix))
        if low <= destination < high:
            matches.append((high-low, int(cost), int(interface)))
    return min(matches)[-1]


def _schedule(quantum, arrivals, bursts, newcomer):
    # 到达事件和重新入队事件分别排序，记录完整运行区间。
    ready = sorted((at, 0, i) for i, at in enumerate(arrivals))
    remaining = bursts.copy()
    completions = [0] * 3
    trace = []
    start = {}
    now = 0
    while ready:
        at, _, i = min(ready)
        assert at <= now
        ready.remove(min(ready))
        trace.append("甲乙丙"[i])
        start.setdefault(i, now)
        duration = min(remaining[i], quantum)
        remaining[i] -= duration
        now += duration
        if remaining[i]:
            ready.append((now, 1 if newcomer else -1, i))
        else:
            completions[i] = now
    return trace, completions, start


def _pipeline_trace(sequence, forwarded):
    # 从理想的排程开始，按数据依赖将后续指令整体推迟。
    times = [3 + i for i in range(len(sequence))]
    for i, task in enumerate(sequence):
        for from_task in {"C":"A", "D":"B", "E":"CD"}.get(task, ""):
            delay = (2 if from_task in "AB" else 1) if forwarded else 3
            stalls = max(0, times[sequence.index(from_task)] + delay - times[i])
            for pos in range(i, len(sequence)):
                times[pos] += stalls
    return times


class AdditionalFormsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = standard_408(2027, 0)["draft"]["items"]
        cls.forms = [(level, diversify(source, i * 32 + 31, level)) for i in range(32)
                     for level in LEVELS]

    def test_switches_and_structure(self):
        source = standard_408(2027, 0)["draft"]["items"]
        alternatives = ("稳定归并与跨段计数", "五级流水线的数据相关", "时间片轮转与入队次序", "GBN 与 SR 的确认和重传")
        for level in LEVELS:
            for seed in range(32):
                layout = standard_408(2027, seed, level)
                self.assertTrue(layout["complete"])
                items = layout["draft"]["items"]
                self.assertEqual([(r["number"],r["kind"],r["chapter"],r["points"]) for r in items],
                                 [(r["number"],r["kind"],r["chapter"],r["points"]) for r in source])
                for bit, number in enumerate((41, 44, 45, 47)):
                    row = items[number-1]
                    self.assertEqual(row["topic"] == alternatives[bit], bool(seed & (1 << bit)))
                    self.assertRegex(row["explanation"], r"\d+ ?分")
                    if seed & (1 << bit):
                        self.assertIn("评分参考", row["explanation"])
                        scores = re.findall(r"（(\d+) 分）", row["question"])
                        self.assertEqual(sum(map(int, scores)), row["points"])
                self.assertEqual(items[34]["topic"] == "海明码的校验组定位", bool(seed & 8))
                self.assertEqual(items[2]["topic"] == "栈的最小容量", bool(seed & 16))
                self.assertEqual(items[35]["topic"], "最长前缀与路由选择")
                self.assertEqual(len(re.findall(r"[A-F]{2}=\d+", items[41]["question"])), 9)

    def test_stack_hamming_and_route(self):
        for _, rows in self.forms:
            stack, code, route = [rows[i-1] for i in (3,35,36)]
            self.assertEqual(_choice_value(self, stack), _stack_peak(stack["question"]))
            self.assertEqual([_choice_value(self, code)], _corrected_bit(code["question"]))
            self.assertEqual(_choice_value(self, route), _best_interface(route["question"]))

    def test_merge_and_pairs(self):
        for level, rows in self.forms:
            row = rows[40]
            lines = row["question"].splitlines()
            left, right = [re.findall(r"([A-Z])=(\d+)", text) for text in lines[1:3]]
            combined = left + right
            ordered = sorted(combined, key=lambda pair:int(pair[1]))
            a, b, c = row["answer"].splitlines()
            self.assertEqual(re.findall(r"[A-Z]",a), [name for name,_ in ordered])
            i = j = steps = 0
            while i < len(left) and j < len(right):
                steps += 1
                if int(left[i][1]) <= int(right[j][1]):
                    i += 1
                else:
                    j += 1
            self.assertEqual(_numbers(b), [2,steps])
            self.assertIn("左段" if i == len(left) else "右段", b)
            if level == "basic":
                target = re.search(r"关键字为 (\d+)", lines[-1])[1]
                self.assertEqual(re.findall(r"[A-Z]", c), [k for k,v in right+left if v==target])
                self.assertIn("不稳定",c)
            else:
                factor = 2 if "x > 2y" in lines[-1] else 1
                pairs = sum(int(x)>factor*int(y) for _,x in left for _,y in right)
                self.assertEqual(_numbers(c), [3,pairs])

    def test_pipeline_trace(self):
        for level, rows in self.forms:
            row = rows[43]
            stem = row["question"]
            order = re.search(r"指令次序为 ([A-G、]+)",stem)[1].split("、")
            a,b,c = row["answer"].splitlines()
            raw = _pipeline_trace(order,False)
            self.assertEqual(_numbers(a), [1,*raw])
            total = raw[-1]+2
            if level == "basic":
                tick = int(re.search(r"周期为 (\d+) ns",stem)[1])
                extra = total-len(order)-4
                self.assertEqual(_numbers(b), [2,extra,total])
                self.assertEqual(_numbers(c), [3,total*tick,extra*tick])
                continue
            bypass = _pipeline_trace(order,True)
            self.assertEqual(_numbers(b), [2,*bypass])
            if level == "standard":
                self.assertEqual(_numbers(c), [3,total,bypass[-1]+2,total-bypass[-1]-2])
            else:
                best = re.findall(r"[A-G]", c)
                self.assertCountEqual(best,order)
                for source, use in ("AC","BD","CE","DE"):
                    self.assertLess(best.index(source),best.index(use))
                self.assertEqual(_pipeline_trace(best,True)[-1]+2,len(order)+4)
                self.assertEqual(_numbers(c), [3,len(order)+4])

    def test_rr_simultaneous_arrival(self):
        for level, rows in self.forms:
            row = rows[44]
            stem = row["question"].splitlines()[0]
            q, *params = _numbers(stem)
            arrivals, bursts = params[:3], params[3:]
            newcomer = "新到进程先入队" in stem
            trace, done, first = _schedule(q,arrivals,bursts,newcomer)
            a,b,c = row["answer"].splitlines()
            self.assertEqual(re.findall("[甲乙丙]",a),trace)
            self.assertEqual(_numbers(b), [2,*done])
            if level == "basic":
                self.assertEqual(_numbers(c), [3,done[1]-arrivals[1],done[1]-arrivals[1]-bursts[1]])
            elif level == "standard":
                total_wait = sum(done)-sum(arrivals)-sum(bursts)
                self.assertEqual(_numbers(c), [3,total_wait,first[2]-arrivals[2]])
            else:
                alt = _schedule(q,arrivals,bursts,not newcomer)[1]
                self.assertEqual(list(map(int,re.findall(r"-?\d+",c))), [3,alt[2],alt[2]-done[2]])

    def test_arq_wrap_and_loss(self):
        for level, rows in self.forms:
            row = rows[46]
            stem = row["question"].splitlines()[0]
            bits = int(re.search(r"占 (\d+) 位",stem)[1])
            base = int(re.search(r"从序号 (\d+)",stem)[1])
            size = int(re.search(r"发送 (\d+) 帧",stem)[1])
            lost = _numbers(re.search(r"序号为 ([0-9、]+) 的帧",stem)[1])
            seq = [(base+i) % (2**bits) for i in range(size)]
            self.assertLessEqual(size, 2**(bits-1))
            self.assertEqual(len(lost), 2 if level=="challenge" else 1)
            self.assertEqual(seq[-1] < seq[0], level != "basic")
            delivered, ack, received, buffer = [], [], [], []
            for index, value in enumerate(seq):
                if value in lost:
                    continue
                if len(delivered) == index:
                    delivered.append(value)
                else:
                    buffer.append(value)
                ack.append(delivered[-1])
                received.append(value)
            a,b,c = row["answer"].splitlines()
            self.assertEqual(_numbers(a), [1,*seq])
            self.assertEqual(_numbers(b), [2,*ack,*seq[len(delivered):]])
            self.assertEqual(_numbers(c), [3,*received,*buffer,*lost])

    def test_variable_degree_and_index_cache(self):
        vertices, costs = set(),set()
        for level, rows in self.forms:
            if level == "basic":
                row = rows[41]
                v = re.search(r"列出 ([A-F]) 的邻接点",row["question"])[1]
                vertices.add(v)
                edges = re.findall(r"([A-F]{2})=\d+",row["question"])
                neighbours = sorted(e.replace(v,"") for e in edges if v in e)
                self.assertEqual(re.findall(r"[A-F]",row["answer"].splitlines()[0]),neighbours)
                self.assertEqual(_numbers(row["answer"].splitlines()[0]),[1,len(neighbours)])
        self.assertGreaterEqual(len(vertices),4)
        for seed in range(128):
            row = diversify(self.forms[0][1], seed*16, "standard")[44]
            if "从 0 编号" not in row["question"]:
                continue
            size,_,direct,_ = _numbers(row["question"].splitlines()[0])
            _,_,*requested = _numbers(row["question"].splitlines()[-1].split("号数据块")[0])
            capacity = 256*size
            chosen = set()
            for index in requested:
                if index >= direct+capacity:
                    chosen.add("root")
                    chosen.add((index-direct-capacity)//capacity)
                elif index >= direct:
                    chosen.add("single")
            cost = len(requested)+len(chosen)
            self.assertEqual(_numbers(row["answer"].splitlines()[-1]),[2,cost])
            costs.add(cost)
        self.assertEqual(costs,{5,6,7})


class OptionReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = standard_408(2027, 0)["draft"]["items"]
        cls.papers = [(level, diversify(rows, 32*i+31, level)) for level in LEVELS for i in range(32)]

    @staticmethod
    def details(row):
        for line in row["explanation"].splitlines()[1:]:
            label, reason = line.split("）。", 1)
            yield int(label.split("（", 1)[1]), reason

    def test_verdicts_follow_shuffled_options(self):
        slots = (*CHOICES, 3, 35, 36)
        seen = {n: set() for n in slots}
        for level, paper in self.papers:
            for n in slots:
                row = paper[n-1]
                stem, *options = row["question"].splitlines()
                if n == 3:
                    expected = _stack_peak(stem)
                elif n == 35:
                    expected, = _corrected_bit(stem)
                elif n == 36:
                    expected = _best_interface(stem)
                else:
                    expected = _objective(n, stem, level)
                self.assertEqual(_choice_value(self, row), expected)
                seen[n].add(row["answer"])
                summary, *notes = row["explanation"].splitlines()
                self.assertTrue(summary.strip())
                self.assertEqual(len(notes), 4)
                for key, opt, note in zip("ABCD", options, notes, strict=True):
                    self.assertTrue(opt.startswith(f"{key}. "), opt)
                    verdict = "正确" if int(opt[3:]) == expected else "错误"
                    prefix = f"{key}. {verdict}（{opt[3:]}）。"
                    self.assertTrue(note.startswith(prefix), note)
                    self.assertGreater(len(note.removeprefix(prefix).strip()), 6)
        for n, letters in seen.items():
            self.assertEqual(letters, set("ABCD"), n)

    def test_options_respect_physical_bounds(self):
        for level, paper in self.papers:
            stack = paper[2]["question"].splitlines()[0]
            count = len(re.findall(r"[A-G]", stack)) // 2
            bounds = {3: (2, count), 9: (1, 7), 13: (0, 8 if level == "standard" else 255),
                      26: (1, 4) if level == "basic" else (0, 24), 35: (1, 12),
                      36: (1, 4), 39: (0, 255)}
            if level == "basic":
                bounds[9] = (0, _numbers(paper[8]["question"])[0]-1)
            if level == "challenge":
                bounds[6] = (0, _numbers(paper[5]["question"].splitlines()[0])[-1])
            bounds[27] = {"basic": (4, 12), "standard": (1, 9), "challenge": (5, 21)}[level]
            for n, (minimum, maximum) in bounds.items():
                for v, _ in self.details(paper[n-1]):
                    self.assertTrue(minimum <= v <= maximum, (level, n, v))
            for n in (19, 34):
                self.assertTrue(all(v > 0 for v, _ in self.details(paper[n-1])))

    def test_probe_and_hamming_reasons(self):
        saw_deleted = False
        for level, paper in self.papers:
            row = paper[8]
            stem = row["question"].splitlines()[0]
            size = _numbers(stem)[0]
            table = {}
            for key in _numbers(stem.split("依次插入 ")[1].split("。")[0]):
                last = next((key+i) % size for i in range(size) if (key+i) % size not in table)
                table[last] = key
            if level == "challenge":
                removed = int(re.search(r"将 (\d+) 的槽", stem)[1])
                table[next(s for s, k in table.items() if k == removed)] = None
            for option, why in self.details(row):
                if level == "basic":
                    if option != last:
                        self.assertIn(str(table[option]) if option in table else "空闲", why)
                else:
                    key = _numbers(stem)[-1]
                    stop = next(i for i in range(size) if (key+i) % size not in table)
                    slot = (key + min(option-1, stop)) % size
                    self.assertIn(f"{slot} 号", why)
                    if slot in table and table[slot] is None:
                        saw_deleted = True
                        self.assertIn("删除标记", why)
            row = paper[34]
            stem = row["question"].splitlines()[0]
            original = re.search(r"[01]{12}", stem)[0]
            for bit, why in self.details(row):
                bits = list(map(int, original))
                bits[bit-1] ^= 1
                bad = [mask for mask in (1, 2, 4, 8)
                       if sum(b for i, b in enumerate(bits, 1) if i & mask) % 2 != ("采用奇校验" in stem)]
                self.assertEqual(_numbers(why), [bit, *bad])
                self.assertEqual("未通过" in why, bool(bad))
        self.assertTrue(saw_deleted)

    def test_safety_counts_and_fifo_trace(self):
        for level, paper in self.papers:
            row = paper[25]
            stem = row["question"].splitlines()[0]
            if level != "basic":
                data = _numbers(stem)
                free, held, need = data[0], data[1:5], data[5:9]
                if level == "challenge":
                    free -= data[9]
                    held[-1] += data[9]
                    need[-1] -= data[9]

                def completions(available):
                    counts = [0]*4
                    for seq in permutations(range(4)):
                        remaining = available
                        for i in seq:
                            if need[i] > remaining:
                                break
                            remaining += held[i]
                        else:
                            counts[seq[0]] += 1
                    return counts

                summary = row["explanation"].splitlines()[0]
                self.assertEqual(_numbers(summary.split("分别有")[1].split("种")[0]), completions(free))
                for total, reason in self.details(row):
                    if "其余条件相同" in reason:
                        start, actual = _numbers(reason)
                        self.assertEqual(actual, free)
                        self.assertEqual(sum(completions(start)), total)
            row = paper[26]
            refs = row["question"].split("访问顺序为 ")[1].split("。")[0].split("、")
            frames, faults, writes = {}, [], []
            for i, ref in enumerate(refs, 1):
                page = ref[0]
                if page not in frames:
                    faults.append(i)
                    if len(frames) == 3 and frames.pop(next(iter(frames))):
                        writes.append(i)
                    frames[page] = False
                frames[page] |= "写" in ref
            self.assertEqual(_numbers(row["explanation"].splitlines()[0]), [*faults, len(faults), *writes])


class ExamVariantsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = standard_408(2026, 592)["draft"]["items"]

    def test_format_and_nonmutation(self):
        old = deepcopy(self.rows)
        for difficulty in LEVELS:
            paper = diversify(self.rows, 72, difficulty)
            self.assertEqual(paper, diversify(old, 72, difficulty))
            self.assertEqual(sum(r["points"] for r in paper), 150)
            self.assertEqual(len(paper), 47)
            for original, variant in zip(old, paper):
                self.assertEqual(set(original), set(variant))
                for key in ("chapter", "page", "number", "kind", "points"):
                    self.assertEqual(original[key], variant[key])
            for n in WRITTEN:
                self.assertIn("评分参考", paper[n-1]["explanation"])
        self.assertEqual(self.rows, old)
        for invalid, diff in ((old[:-1], "standard"), (old, "unknown")):
            with self.assertRaises(ValueError):
                diversify(invalid, 3, diff)

    def test_all_choice_answers(self):
        for level in LEVELS:
            for seed in range(64):
                paper = diversify(self.rows, seed, level)
                for n in CHOICES:
                    row = paper[n-1]
                    stem, *choices = row["question"].splitlines()
                    self.assertEqual([s[:3] for s in choices], ["A. ", "B. ", "C. ", "D. "])
                    values = [int(s[3:]) for s in choices]
                    self.assertEqual(len(set(values)), 4)
                    self.assertEqual(values["ABCD".index(row["answer"])], _objective(n, stem, level))

    def test_graph_from_edge_list(self):
        for seed in range(24):
            paper = diversify(self.rows, seed, "challenge")
            q = paper[41]["question"]
            edges = {k:int(v) for k,v in re.findall(r"([A-F]{2})=(\d+)", q)}
            self.assertEqual(len(edges), 9)
            weight, distance = _graph_reference(edges)
            removed = re.search(r"若边 ([A-F]{2}) 断开", q)[1]
            del edges[removed]
            new_weight, new_distance = _graph_reference(edges)
            a,b,c = paper[41]["answer"].splitlines()
            self.assertEqual(_numbers(a), [1,weight])
            self.assertEqual(_numbers(b), [2,distance])
            self.assertEqual(_numbers(c), [3,new_weight-weight,new_distance-distance])

    def test_cpu_file_and_ipv4_from_stem(self):
        for seed in range(64):
            paper = diversify(self.rows,seed*16,"challenge")
            a,b,c,_,_,_,tick,m,miss,p,branch = _numbers(paper[42]["question"].splitlines()[0])
            base = a + 2*b + 3*c
            cycles = base + m*miss + p*branch
            self.assertEqual(_numbers(paper[42]["answer"]),
                             [1,base,2,cycles,cycles*tick,3,(base+p*branch)*(tick+1),(base+m*miss)*tick])
            size,_,direct,count = _numbers(paper[44]["question"].splitlines()[0])
            tail = _numbers(paper[44]["question"].splitlines()[-1])[1]
            slots = size*256
            self.assertEqual(_numbers(paper[44]["answer"]),
                             [1,slots,1+ceil((count-direct)/slots),2,tail+3,3*tail])
            ip = paper[46]
            data = int(re.search(r"应用数据 (\d+)", ip["question"])[1])+8
            first, second = (int(v)-20 for v in re.findall(r"MTU 为 (\d+)", ip["question"]))
            starts = list(range(0,data,first))
            pieces = [(j,min(j+second,i+first,data)) for i in starts
                      for j in range(i,min(i+first,data),second)]
            lost = int(re.search(r"第 (\d+) 片",ip["question"])[1])
            lo, hi = pieces[lost-1]
            one,two,three = ip["answer"].splitlines()
            self.assertEqual(_numbers(one), [1,data+20,len(starts)])
            self.assertEqual(_numbers(two), [2,*[v//8 for v in starts]])
            self.assertEqual(_numbers(three), [3,lo//8,lo-8,hi-9])

    def test_standard_forms_change_across_seeds(self):
        forms = {n:set() for n in WRITTEN}
        for seed in range(40):
            paper = diversify(self.rows,seed,"standard")
            for n in WRITTEN:
                forms[n].add(re.sub(r"\d+|[A-F]{2}", "", paper[n-1]["question"].splitlines()[-1]))
        for found in forms.values():
            self.assertGreaterEqual(len(found),2)
