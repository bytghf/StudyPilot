"""仅核对已定位的原题或用户给出的条件，禁止从相似题补页表。"""

from __future__ import annotations

from collections.abc import Iterator
import re
import unicodedata


PAGE_TABLE_MISSING = (
    "无法核对本题所需的页表。请打开原页查看，或补充清晰的页表图片或文字"
    "（页号、页框号和存在位）。已知页大小时，逻辑地址除以页大小，商是页号，余数是页内偏移。"
    "不能套用其他例题的映射。若存在位为 0，会触发缺页，未给出调入后的页框就不能确定最终物理地址。"
)
PAGE_FAULT_UNRESOLVED = (
    "本题涉及的页表项存在位为 0，会触发缺页。页内偏移不变，原表项中的旧页框不能直接使用。"
    "题目未明确调入后的页框号，无法确定最终物理地址。请核对原页或补充调入结果。"
)

_TABLE_REF = re.compile(
    r"页表(?:项|内容|信息|情况|映射|数据|结构|的内容|的情况)?(?:为|见|如|在|参见|列于)?"
    r"(?:[下左右附][图表]|[图表]所示|图中|图\d|如图|见图|如下|所示|图略|见附件)|"
    r"(?:下[图表]|如图|[图表]中|所给[图表]).{0,15}页表"
)
_TRANSLATE = re.compile(r"物理地址|实地址|物理块号|页框号|是否缺页|地址转换")
_FRAME = r"(?:物理(?:页框|页|块)|页框|页帧|块|帧)(?:号)?"
_BIT = r"(?:存在|有效|驻留|在内存|在场|状态)位"
_NUM = r"\d{1,18}"
_ASSIGN = r"(?:为|是|=|:)?"
_PAGE_LABEL = rf"(?:逻辑|虚)?页号?{_ASSIGN}"
_PAGE = rf"{_PAGE_LABEL}({_NUM})"
_FAULT = re.compile(rf"{_BIT}(?:为|是|=|:)0(?!\d)")
# 整个分句须能说明调入结果。“未调入”“调入失败”和可选页框都不是已知映射。
_LOADED = re.compile(
    rf"(?:缺页后)?(?:操作系统|系统)?(?:(?:已经?)?(?:将|把))?(?:{_PAGE_LABEL}{_NUM}|该页|此页)?"
    rf"(?:缺页后)?(?:实际)?(?:已经?)?被?(?:成功)?调入(?:后)?(?:的|到)?{_FRAME}{_ASSIGN}({_NUM})"
)
_MAPPING = re.compile(
    _PAGE + r"[,、;]?(?:映射到|对应[的于]?|装入|在|->|→)?"
    rf"{_FRAME}{_ASSIGN}({_NUM})(?!\d)"
)
_SIZE = re.compile(
    rf"(?:页(?:面|框)?(?:大小|长度|长)|每页(?:大小|长度)?){_ASSIGN}({_NUM})([km]?i?b?|字节)",
    re.I,
)
_ADDRESSES = re.compile(
    rf"(?:逻辑地址|线性地址|虚拟?地址|访问|计算|求出?)(?:分别)?{_ASSIGN}"
    rf"({_NUM}(?:[和与及、,]{_NUM})*)(?![\dxX])"
)


def _targets(text: str) -> set[int]:
    """只对可明确分解的十进制地址逐页核对，题号与表号不作地址。"""
    size = _SIZE.search(text)
    if not size:
        return set()
    unit = size[2][:1].lower()
    length = int(size[1]) * {"k": 1024, "m": 1024**2}.get(unit, 1)
    if not length:
        return set()
    return {
        int(address) // length
        for match in _ADDRESSES.finditer(text)
        for address in re.findall(_NUM, match[1])
    }


def _rows(text: str) -> Iterator[tuple[int, int | None]]:
    """只接收有列名的文字表格，避免把题号、图号或一行地址当作映射。"""
    labels = {"page": r"(?:逻辑|虚)?页号", "frame": _FRAME, "bit": rf"{_BIT}|[Pp]"}
    header = {}
    width = 0
    for line in text.splitlines():
        if not line.strip() or re.fullmatch(r"[-| :]+", line):
            continue
        cells = re.split(r"[|\s]+", line.strip(" |\t"))
        if "页号" in line:
            width = len(cells)
            header = {
                key: i
                for i, cell in enumerate(cells)
                for key, pattern in labels.items()
                if re.fullmatch(pattern, cell)
            }
            continue
        if not {"page", "frame"} <= header.keys():
            continue
        if len(cells) != width or not re.fullmatch(_NUM, cells[header["page"]]):
            header.clear()
            continue
        page = int(cells[header["page"]])
        frame = cells[header["frame"]]
        present = cells[header["bit"]] if "bit" in header else "1"
        if present == "0":
            yield page, None
        elif present == "1" and re.fullmatch(_NUM, frame):
            yield page, int(frame)


def _unresolved_fault(raw: str, targets: set[int], faults: set[int]) -> bool:
    """一页的调入结果不能填补另一页的缺页。只有唯一缺页时才接受“该页”的指代。"""
    loaded: dict[int | None, set[int]] = {}
    unspecified_fault = False
    for line in raw.splitlines():
        text = re.sub(r"\s+", "", line)
        for row in re.split(rf"[。;?!]|(?={_PAGE_LABEL}\d)", text):
            if not row or re.search(r"若|如果|假如|假设", row):
                continue
            named = re.match(_PAGE, row)
            if _FAULT.search(row):
                if named:
                    faults.add(int(named[1]))
                else:
                    unspecified_fault = True
        # 判断条件时保留页号之前的文字，避免将“若将页号3调入…”截成肯定句。
        for sentence in re.split(r"[。;!]", text):
            if re.search(r"若|如果|假如|假设", sentence):
                continue
            page = None
            for clause in sentence.split(","):
                if named := re.search(_PAGE, clause):
                    page = int(named[1])
                if frame := _LOADED.fullmatch(clause):
                    loaded.setdefault(page, set()).add(int(frame[1]))
                elif re.search(r"调入(?:失败|未成功|没有成功)$", clause):
                    loaded.pop(page, None)
    unnamed = loaded.pop(None, set())
    if unspecified_fault and len(unnamed) != 1:
        return True
    if unnamed and len(faults) == 1 and not unspecified_fault:
        loaded.setdefault(next(iter(faults)), set()).update(unnamed)
    # 重复确认同一页框可接受。同页多个不同页框不能按出现顺序猜测。
    return any(len(loaded.get(p, ())) != 1 for p in (faults & targets if targets else faults))


def page_table_notice(query: str, evidence: str) -> str | None:
    """evidence 只能是当前题的文字，没有精确匹配的原题时传空串。"""
    raw = unicodedata.normalize("NFKC", query + "\n。\n" + evidence)
    text = re.sub(r"\s+", "", raw)
    if "页表" not in text and not (
        _SIZE.search(text) and re.search(r"(?:逻辑|线性|虚拟?)地址", text)
    ):
        return None
    # 普通概念、页表空间占用、其他类型的图表均不需要地址映射。
    if not _TABLE_REF.search(text):
        if not _TRANSLATE.search(text):
            return None
        if not _ADDRESSES.search(text) and not _FAULT.search(text) and (
            re.search(r"如何|怎样|怎么|原理|方法", text)
            or not re.search(r"(?:根据|依据|查|按|利用).{0,8}页表", text)
        ):
            return None

    mappings = set(_rows(raw))
    for page, frame in _MAPPING.findall(text):
        mappings.add((int(page), int(frame)))
    if re.search(r"页表(?:如下|为|是)?:?\d+(?:→|->)", text):
        for page, frame in re.findall(rf"({_NUM})(?:→|->)({_NUM})", text):
            mappings.add((int(page), int(frame)))
    targets = _targets(text)
    if _unresolved_fault(raw, targets, {p for p, frame in mappings if frame is None}):
        return PAGE_FAULT_UNRESOLVED
    if targets:
        mappings = {pair for pair in mappings if pair[0] in targets}
    pages = {page for page, _ in mappings}
    if not pages or targets - pages or len(pages) != len(mappings):
        return PAGE_TABLE_MISSING
    return None
