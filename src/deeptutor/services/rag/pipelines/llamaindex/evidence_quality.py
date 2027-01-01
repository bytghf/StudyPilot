"""区分检索候选和可用于答疑的证据。融合排名、向量相似度均不是置信度。"""

from __future__ import annotations

import re
from typing import Any
import unicodedata


# 限定查词、逐字查证和短概念查询。开放式意译不设置通用向量阈值。
_QUOTED = re.compile(r'[“「"]([^”」"\n]{2,80})[”」"]')
_FILE = re.compile(
    r'[^，。！？、\s《》]{1,120}\.(?:pdf|docx?|txt|md|pptx?|epub)(?![a-z0-9])', re.I
)
_PREFIX = re.compile(
    r"^(?:(?:请问|请|只|仅|使用|根据|依据|用|查找|查询|搜索|检索|解释一下|解释|"
    r"什么是|讲义|原文|文档|书中|资料|课件|教材|知识库|中的|里的|中|里|关于)\s*)+"
)
_SUFFIX = re.compile(
    r"(?:的?(?:定义|含义|原文|概念))?(?:是什么|是什么意思|怎么定义|如何定义)?[？?。！!]*$"
)
_BROWSE = re.compile(
    r"查看|所选|原文|目录|这本|资料|测试|文件|讲解|回答|内容|全文|概述|总结|摘要|介绍|要点|阅读|选中|文档"
)
_WORD = re.compile(r"[\u3400-\u9fffA-Za-z0-9_+.-]{2,32}")
_MARKER_WORD = re.compile(r"(?<![a-z0-9_])(?:tag|marker|label)s?(?![a-z0-9_])")


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _term(query: str) -> str:
    text = _normalize(query).strip()
    # 有明确主题时，文件名和问法不属于主题。不能用无关向量补齐。
    specific = re.search(
        r"(?:请说明|介绍一下|请介绍|请解释|解释一下|什么是)"
        r"([\u3400-\u9fffA-Za-z0-9_-]{2,24}?)"
        r"(?:的(?:原理|定义|含义|作用|概念)|是什么|如何工作|为何|为什么|是否|[？?。！!]*$)",
        text,
    )
    if specific and not _BROWSE.search(specific[1]) and not re.search(
        r"为什么|为何|如何|怎么|哪些|怎样|区别|比较|举例|这种|这个|上面|这样", specific[1]
    ):
        return specific[1]
    if _BROWSE.search(text) and not re.search("定义|含义|什么是|是什么", text):
        return ""
    term = _PREFIX.sub("", _FILE.sub("", text).strip("《》 ，。"))
    term = _SUFFIX.sub("", term).strip()
    if not _WORD.fullmatch(term) or _BROWSE.search(term):
        return ""
    if re.search(r"如何|为什么|怎么|是否|怎样|哪些|区别|联系|比较|举例|推导|求证|第\d|题号|答案|解析", term):
        return ""
    if any(s in text for s in ("定义", "含义", "什么是", "是什么")):
        return term
    if len(term) <= 10 or term.isascii() or term.endswith("是多少"):
        return term
    return ""


def _topic_exercise(query, nodes, storage_dir, raw_root, document_keys, top_k):
    """优先采用有明确主题词的唯一题目。短词、并列询问和弱匹配保留原有检索顺序。"""
    from .exercise_spans import exercise_spans

    # 文件名容易与标题、页眉相同，本身不构成对问题主题的支持。
    text = _FILE.sub(" ", _normalize(query))
    if len(text) < 7 or len(text) > 200 or re.search(r"比较|分别|对比|区别|不同|例题|习题|\d", text):
        return None
    grams = set(re.findall(r"(?=([\u3400-\u9fff]{2}))", text))
    if not grams:
        return None
    ranked = {}
    for hit in nodes:
        body = _normalize(hit.node.text)
        # 同一页多个标题不能把另一题的主题词借给第一题。
        labels = list(re.finditer(r"(?m)^\s*(例题\s*\d{1,4}(?:[.\-]\d{1,4})?)", body))
        if len(labels) != 1 or not re.search(
            r"[\u3400-\u9fff]{4}", body[labels[0].end():]
        ):
            continue
        if not any(
            text[i:i + 4] in body for i in range(len(text)-3)
            if re.fullmatch(r"[\u3400-\u9fff]{4}", text[i:i+4])
        ):
            continue
        label = labels[0][1].replace(" ", "")
        score = sum(g in body for g in grams)
        ranked[label] = max(score, ranked.get(label, 0))
    if not ranked:
        return None
    best = max(ranked.values())
    winners = [k for k, score in ranked.items() if score == best]
    if len(winners) != 1:
        return []
    return exercise_spans(winners[0], nodes, storage_dir, raw_root, document_keys, top_k)


def select_passages(query: str, nodes: list[Any], *, storage_dir=None, raw_root=None,
                    document_keys=None, top_k=5) -> list[Any]:
    """只在明确查词时抑制无关补位，保留原有的候选顺序。"""
    figure = re.fullmatch(r"\s*(图|表)\s*(\d+(?:[.-]\d+)?)\s*", _normalize(query))
    if figure:
        label = re.compile(figure[1] + r"\s*" + re.escape(figure[2]) + r"(?!\d|[.-]\d)")
        return [hit for hit in nodes if label.search(_normalize(hit.node.text))]
    # 指定逐字原句时禁止用主题相近的例题代替原句。
    literal = bool(_QUOTED.search(_normalize(query)) and re.search("原文|原句|逐字|包含|检索|查找", query))
    if literal:
        phrases = _QUOTED.findall(_normalize(query))

        def contains_phrases(hit):
            body = _normalize(hit.node.text)
            for phrase in phrases:
                if phrase.isascii():
                    if not re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", body):
                        return False
                elif re.sub(r"\s+", "", phrase) not in re.sub(r"\s+", "", body):
                    return False
            return True

        return [hit for hit in nodes if contains_phrases(hit)]
    if storage_dir is not None:
        spans = _topic_exercise(query, nodes, storage_dir, raw_root, document_keys, top_k)
        if spans is not None:
            return spans
    term = _term(query)
    if not term:
        return nodes
    pattern = None
    if term.isascii():
        pattern = re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])")
    elif term in {"标记", "标签", "标识"} and not _QUOTED.search(query) and not re.search(
        r"逐字|原句|原文|包含|查找|检索", query
    ):
        # 外文课件常用 tag / marker / label。只接受原词或独立英文词，不让 stage 等子串通过。
        return [
            hit for hit in nodes
            if term in re.sub(r"\s+", "", _normalize(hit.node.text))
            or _MARKER_WORD.search(_normalize(hit.node.text))
        ]
    elif len(term) >= 4 and not _QUOTED.search(query) and not re.search("逐字|原句", query):
        # 允许“下一跳地址”匹配“下一跳的链路地址”。前后两部分都要出现。
        pattern = re.compile("|".join(
            re.escape(term[:i]) + r"[\u3400-\u9fff]{0,4}" + re.escape(term[i:])
            for i in range(2, len(term)-1)
        ))

    def matches(hit):
        text = _normalize(hit.node.text)
        if not term.isascii():
            text = re.sub(r"\s+", "", text)
        return bool(pattern.search(text)) if pattern else term in text

    exact = [hit for hit in nodes if matches(hit)]
    if exact or len(term) < 5 or term.isascii() or _QUOTED.search(query) or "逐字" in query:
        return exact
    # 主题词与问法可分散出现。至少两个独立的相邻双字词能在同页找到，
    # 只共享「元素」「条件」等一个通用词不能作为依据。
    def supported(hit):
        text = _normalize(hit.node.text)
        offsets = [i for i in range(len(term) - 1) if term[i:i + 2] in text]
        return bool(offsets) and offsets[-1] - offsets[0] >= 2

    return [hit for hit in nodes if supported(hit)]
