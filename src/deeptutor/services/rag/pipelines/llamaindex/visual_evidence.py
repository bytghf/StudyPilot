"""对唯一定位的文字证据检查显式读图要求，不读取相邻页面。"""

from __future__ import annotations

import re
import unicodedata

from .page_table_evidence import PAGE_FAULT_UNRESOLVED, page_table_notice


_TEXT_TASK = re.compile(
    r"摘录|抄录|翻译|译成|译为|复述|朗读|改写|概括|在哪一页|只看|仅看|"
    r"什么是|是什么意思|含义|定义|概念|作用|原理|区别|思路|方法|"
    r"(?:如何|怎样|怎么)(?:根据|利用|查)?页表(?:来)?计算物理地址|(?:不用|不必|无需|忽略)(?:看|读|参考)?[图表]"
)
_READ_TASK = re.compile(
    r"计算(?!机)|求(?!助)|解答|作答|解题|怎么算|怎么做|怎么解|做这|解这|"
    r"答案|判断|分析|指出|写出|画出|多少|几(?:条|个|次|秒|毫秒)|哪(?:条|个|项)|"
    r"(?:解释|讲解|解析)(?:一下)?(?:这道题|本题|这题|题目|选区)"
)
_FIGURE = re.compile(
    r"(?:如|见|根据|依据|参照|按照|利用|由|从|所给)(?:上|下|左|右|附)?图(?:所示|中|可[知得见看]|[0-9,。:、]|$)|"
    r"(?:如|见|根据|依据|参照|按照|利用|由|从|所给)(?:上|下|左|右|附)图(?!论)|"
    r"(?:下图|上图|左图|右图|附图)(?:所示|中|的|是|为|给出|[,:。]|$)|"
    r"(?:如下|见下)图(?!论)|(?<![向权])图中(?:的)?(?:从|由|[A-Za-z]|最短|箭头|拓扑|网络|路径|电路|节点|结点|阴影|区域|曲线|矩阵)|"
    r"(?:配图|附图|题中图|原图(?!论)|题目的图|题的图)"
)
_TABLE = re.compile(
    r"(?:如|见|根据|依据|参照|按照|利用|所给)(?:上|下|附)?表(?:所示|中|[0-9,。:、]|$)|"
    r"(?:如|见|根据|依据|参照|按照|利用|所给)(?:上|下|附)表(?![达示])|"
    r"(?:下表|上表|附表)(?:所示|中|的|是|为|给出|列出|[,:。]|$)|(?:如下|见下)表(?!达)"
)
# 判断文字中是否另有可供核对的条件，不据此断言解题信息完整。
_DATA = re.compile(
    r"(?:[A-Za-z][A-Za-z0-9]{0,12}(?:[-→>]{1,2}\w{1,10})?|边长|长度|宽度|底|高|权值|代价|时间|半径|直径|斜率)"
    r"\s*(?:=|:|为|是)\s*[-+]?\d"
)


def _has_numeric_row(raw: str) -> bool:
    for line in raw.splitlines():
        fields = re.split(r"[\s,|]+", line.strip(" \t|"))
        if len(fields) >= 3 and all(re.fullmatch(r"[-+]?\d+(?:\.\d+)?", x) for x in fields[1:3]):
            return True
    return False


def visual_gap(query: str, text: str, *, numbered: bool = False) -> str | None:
    """只在用户明确需要图表且没有相关文字条件时返回固定提示类型。"""
    norm = unicodedata.normalize("NFKC", query)
    ask = re.sub(r"\s+", "", norm)
    if (_TEXT_TASK.search(ask) or (numbered and re.search(r"原文|题面", ask))
            or ("页内偏移" in ask and "物理地址" not in ask)):
        return None
    if not numbered and not (_READ_TASK.search(ask) or _FIGURE.search(ask) or _TABLE.search(ask)):
        return None
    if notice := page_table_notice(query, text):
        return "page_fault" if notice == PAGE_FAULT_UNRESOLVED else "page_table"
    body = unicodedata.normalize("NFKC", text)
    stem = re.sub(r"\s+", "", body)
    if _FIGURE.search(ask) or _FIGURE.search(stem):
        reason = "figure"
    elif _TABLE.search(ask) or _TABLE.search(stem):
        reason = "table"
    else:
        return None
    raw = norm + "\n" + body
    if _has_numeric_row(raw):
        return None
    # 题干里孤立的编号或参数不能代替整张图，另给出的文字条件则交由模型核对。
    if (_DATA.search(norm) or len(_DATA.findall(body)) > 1
            or (_DATA.search(body) and re.search(r"半径|边长|直径|斜率", body))):
        return None
    if "页表" in raw and re.search(r"页框|物理块|→|->", raw):
        return None
    return reason
