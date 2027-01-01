"""Choose among intact, validated mock papers. Never copy personal evidence into a paper."""
from __future__ import annotations

# Only explicit matches to an existing paper slot. No inferred prerequisites.
_ARQ = "GBN 与 SR 的确认和重传"
_MATCH = {
    "GBN 与 SR": _ARQ, "GBN 超时重传": _ARQ, "GBN 累计确认": _ARQ,
    "SR 乱序帧确认": _ARQ, "SR 选择重传": _ARQ, "GBN 协议": _ARQ,
    "页号与页内偏移量": "二级页表寻址", "二级页表偏移量": "二级页表寻址",
    "二级页表索引": "二级页表寻址", "分页地址转换": "二级页表寻址",
    "页内偏移量": "二级页表寻址", "快表与访存次数": "快表与平均访存时间",
    "进程调度": "时间片轮转与入队次序", "Cache 地址映射": "组相联映射与替换",
    "指令流水线": "五级流水线的数据相关", "归并排序": "稳定归并与跨段计数",
    "子网划分": "IPv4 子网划分", "最长前缀匹配": "最长前缀与路由选择",
    "行列式": "行列式性质", "联合概率密度": "联合密度与条件分布",
    "极大似然估计": "极大似然与无偏估计", "线性方程组": "参数方程组与解空间",
    "隐函数求导": "隐函数", "偏导数与全微分": "多元函数微分",
    "CPU 执行时间": "处理器性能", "补码与溢出": "补码运算与截断",
    "存储器扩展": "存储芯片扩展", "死锁与安全序列": "安全状态检查",
    "文件索引": "文件多级索引", "中断与 DMA": "DMA 与中断",
    "滑动窗口": "带宽时延积与发送窗口",
    "幂级数收敛域": "幂级数", "积分换元": "换元积分", "反常积分收敛性": "反常积分",
}


def covered_topics(item):
    """Only count a specific task in a broad chapter when it appears in the prompt."""
    label = item["topic"]
    stem = item.get("question", "").split("\nA.", 1)[0]
    result = {label}
    if label == "数据链路层" and "选择重传" in stem and "窗口" in stem and "序号" in stem:
        result.add("SR 窗口")
    elif label == "传输层" and "TCP" in stem and "累计确认号" in stem:
        result.add("TCP 累计确认号")
    elif label == "树" and "哈夫曼编码" in stem:
        result.add("哈夫曼编码")
    elif label == "无向带权图":
        if "最短路径" in stem:
            result.add("最短路径")
        if "最小生成树" in stem or "使各点连通的最低总权值边集" in stem:
            result.add("最小生成树")
    elif label == "平面区域与积分":
        if "面积" in stem:
            result.add("定积分与几何面积")
        if "旋转" in stem and "体积" in stem:
            result.add("旋转体体积")
        if "二重积分" in stem or "∬" in stem:
            result.add("二重积分")
        if "两种次序" in stem or "交换积分次序" in stem:
            result.add("交换积分次序")
    elif label in ("对称矩阵的谱", "实对称矩阵与正交分解") and "特征值" in stem:
        result.add("特征值与特征向量")
    return result


def select_paper(first, generate, topics):
    # 同一考点只占一个名额，先按本轮证据排序，再取最多八个。
    subject = "408" if first["draft"]["subject"] == "408" else "math"
    targets = {}
    for item in sorted(topics, key=lambda r: (r.get("priority", 0), r.get("updated_at", 0)), reverse=True):
        if item["subject"] != subject or item["status"] not in ("confused", "mistake", "repeated"):
            continue
        label = _MATCH.get(item["topic"], item["topic"])
        weight = item.get("priority", 2 if item["status"] == "mistake" else 1)
        if not weight:
            continue
        targets[label] = max(targets.get(label, 0), weight)
        if len(targets) >= 8:
            break

    def score(paper):
        found = targets.keys() & set().union(*(covered_topics(q) for q in paper["draft"]["items"]))
        return len(found), sum(targets[name] for name in found)

    best = first
    rank = score(first)
    for _ in range(7):
        if rank[0] == len(targets):
            break
        candidate = generate()
        if not candidate["complete"] or candidate["draft"]["structure"] != first["draft"]["structure"]:
            continue
        value = score(candidate)
        if value > rank:
            rank, best = value, candidate
    best["coverage"] = {"considered": len(targets), "matched": rank[0]}
    return best
