"""按确定的题号提取同一版本的题干、续页与解答。仅处理已校验的检索命中。"""

from __future__ import annotations

from collections import defaultdict
from copy import copy
from pathlib import Path
import re
from typing import Any

from .exercise_lookup import _COUNT, _MISSING_INPUT, _missing_unit, _normal, missing_reason

# 不将年份、图号、公式编号、小数或章节号视为题号。
_NUMBER = r"\d{1,4}(?:[.-]\d{1,4})?(?!\d|[.-]\d)"
_LABEL = rf"(例题?|思考题|练习题|习题|题号|第|解析|解答|答案)[ \t:]*({_NUMBER})"
_REQUEST = re.compile(_LABEL)
_MARK = re.compile(
    rf"(?:^|(?<=[。!?;])|(?<=  ))[ \t#*【\[]*{_LABEL}", re.M
)
_BARE = re.compile(rf"^[ \t]*({_NUMBER})(?:[.、][ \t]+|[ \t]+)", re.M)
_EDGES = re.compile(
    r"^[ \t#*【\[]*(?:第[ 一二三四五六七八九十百零0-9]+[章节]|"
    r"小结|本章总结|本节小结|附录|定义|定理|推论|知识点|参考文献|习题课|"
    r"习题\s*$|练习题\s*$|思考题\s*$|答案与解析\s*$)", re.M
)
_SOLUTION = re.compile(r"^[ \t*【\[]*(?:分析|解析|解答|解|答案)(?:[:】\]]|[ \t]|$)", re.M)
_FIGURE = re.compile(r"如图|见图|图示|下图|配图|图中|图\s*\d")
_OPEN = re.compile(
    r"(?:[,:;=+*/(<≤≥∫∑-]|或|若|与|为|和|且|的|设|满足|如下|分别|"
    r"求|已知|其中|由|当|函数|可得|下页|下一页继续|如图所示)[。:]?$"
)
_LEAD = re.compile(
    r"(?:\(\s*\d+\s*\)|[A-D][.、)]|[①-⑩]|(?:图|表)\s*\d|"
    r"其中|并求|试求|试证|求证|证明[: ]|因此|由图|由上式|所以|"
    r"\\(?:frac|begin|int|sum|left)|[∫∑√≤≥=$]|[A-Za-z]\s*(?:=|\([^)]*\)\s*=))"
)
_CONTINUED = re.compile(r"^[\s:】\](]*续")
_BACK_REFERENCE = re.compile(
    r"(?:承接?|续接?|沿用|沿着|依照|按(?:照)?|根据|由|使用|依据|接着)"
    r"(?:上|前)一?页(?:[的中所]|规则|条件|数据|结果|参数|公式|图|表|步骤|继续|[，,。:]|$)"
)
_MAX_PAGES = 6
_PUNCTUATION = str.maketrans("：；！？（）－–—．，０１２３４５６７８９", ":;!?()---.,0123456789")
_EQUATION = re.compile(r"^[（(]?\d+(?:\.\d+)?(?:[+\-×÷*/]\d+(?:\.\d+)?[)）]?)+=")
_SUPPLEMENT = re.compile(
    r"(?:另(?:外)?(?:需|收|付|加|有|计|扣)|额外|还(?:需|应|要)|加收|另行|固定费用|"
    r"抵扣|扣减|减免|立减|返还|折扣|优惠|税率|统一收|均须|均需|每(?:台|件|人|份|组|张|辆|箱|个|套))"
)


def _linked_continuation(previous: str, body: str) -> bool:
    """补充条件仍须与上页有联系。调用前已按同一版物理页及题号边界裁剪。"""
    prior = re.sub(r"\s+", "", previous)
    first = re.sub(r"\s+", "", body.splitlines()[0])[:160]
    if not first or re.match(r"^(?:\d+[、)]|练习|新题|另一(?:题|例|个)|反例|附表|附注|无关)", first):
        return False
    if m := re.match(r"^(?:图|表|公式|式)\s*(\d+(?:[.-]\d+)?)", first):
        if re.search(re.escape(m[0]) + r"(?![\d.-])", prior):
            return True
    # 题干也可能用「问……。」提出问题，句号不代表条件已经完备。
    if not re.search(r"[?？]|(?:^|[。;!:,])(?:请|试)?问|求|计算|需要|多少|几[件个台张元枚]", prior):
        return False
    if _EQUATION.match(first):
        # 算式的操作数应在题中出现，不能把后页任意算式当成本题解。
        operands = re.findall(r"\d+(?:\.\d+)?", first.split("=", 1)[0])
        return any(re.search(rf"(?<![\d.]){re.escape(n)}(?![\d.])", prior) for n in operands)
    # 紧接题干的计数条件，可以补齐上页「每单位」缺失的乘数或指出其缺失。
    measure = _missing_unit(prior)
    if measure and (
        re.search(rf"(?<!每){_COUNT}{measure}|{measure}数(?:为|是)?{_COUNT}", first)
        or (_MISSING_INPUT.search(first) and re.search(rf"{measure}数|数量", first))
    ):
        return True
    if not (_SUPPLEMENT.search(first) and re.search(_COUNT, first)):
        return False
    # 两页共享一个实词、计量单位或价格语境，不因出现数字就拼入无关文字。
    return (
        any(word in prior for word in re.findall(r"(?=([\u4e00-\u9fff]{2}))", first))
        or bool(re.search(r"价|元|费用|金额|付款|支付", prior)
                and re.search(r"价|元|费|款|支付|折|优惠|抵扣|减免|税率", first))
    )


def _kind(label: str) -> str:
    if label in ("题号", "第"):
        return "题"
    if label in ("解析", "解答", "答案"):
        return "解析"
    return {"例": "例题", "练习题": "习题"}.get(label, label)


def _tag(match: re.Match) -> tuple[str, str] | None:
    if (match[1] == "例" and match.start(1) > 0
            and match.string[match.start(1) - 1] in "举比示案惯用特类"):
        return None
    if match[1] == "第" and not match.string[match.end():].lstrip().startswith("题"):
        return None
    if re.match(r"\s*(?:个|种|组|次|道|本|年|世纪)", match.string[match.end():]):
        return None
    return _kind(match[1]), match[2].replace("-", ".")


def exercise_intent(query: str) -> tuple[str, str] | None:
    """只接管单题。多题范围由结构化习题查询处理。"""
    text = _normal(query)
    requests = {tag for m in _REQUEST.finditer(text) if (tag := _tag(m))}
    if len(requests) != 1 or re.search(r"\d\s*(?:至|到|~|、)\s*\d", text):
        return None
    return requests.pop()


def _marks(text: str, kind: str):
    """识别段首题号；正文中的“参见例题”不能充当题干。"""
    marks = [(m.start(), _tag(m), m.end()) for m in _MARK.finditer(text) if _tag(m)]
    if kind in {"习题", "思考题", "题"}:
        for match in _BARE.finditer(text):
            number = match[1]
            # 小数只有在习题区、或明确的 2-13 格式下才作为编号。
            if "-" in number or (number.isdigit() and match[0].strip()[-1] in ".、") or (
                "." in number and re.search(r"习题|思考题", text[:match.start()])
            ):
                marks.append((match.start(), (kind, number.replace("-", ".")), match.end()))
    marks.extend((m.start(), None, m.end()) for m in _EDGES.finditer(text))
    return sorted(marks, key=lambda m: m[0])


def _starts(tag, target) -> bool:
    kind, number = target
    return bool(tag and tag[1] == number and (
        tag[0] == kind or (kind == "解析" and tag[0] != "解析")
    ))


def _page_hit(hits):
    """按原始字符位置消除重叠的切片。只复制返回视图，不改动索引中的节点。"""
    hits = sorted(hits, key=lambda h: h.node.start_char_idx or 0)
    first = hits[0]
    if len(hits) == 1:
        return first
    text, end = "", 0
    for hit in hits:
        node = hit.node
        start = node.start_char_idx
        if start is None:
            if node.text not in text:
                text += ("\n" if text else "") + node.text
            continue
        if text and start > end:
            text += "\n"
        text += node.text[max(0, end - start):]
        end = max(end, start + len(node.text))
    return _excerpt(first, text)


def _excerpt(hit, text, **flags):
    if hit.node.text == text and not flags:
        return hit
    node = hit.node.model_copy(update={"text": text, "metadata": {**hit.node.metadata, **flags}})
    result = copy(hit)
    result.node = node
    return result


def _pages(hits: list[Any], storage_dir: Path):
    """从已加载索引按页取相邻节点。ref_doc_id 可对应同内容异名副本，仍须逐项验身份。"""
    candidates = defaultdict(list)
    for order, hit in enumerate(hits):
        idx = hit.node.metadata.get("page_index")
        if type(idx) is int and idx >= 0:
            candidates[idx].append(hit)
        elif not str(hit.node.metadata.get("document_key", "")).lower().endswith(".pdf"):
            # 普通文本只有片段 ID。间隔存放，避免按检索顺序虚构相邻页关系。
            candidates[2 * (order - len(hits))].append(hit)
    anchor = hits[0]
    meta = anchor.node.metadata
    digest = meta.get("source_digest")
    store = None
    if (
        digest and meta.get("parser_signature") and meta.get("source_schema_version") == 1
        and (storage_dir / "docstore.json").is_file()
    ):
        from .storage import _cached_index

        store = _cached_index(storage_dir).docstore

    def get(index):
        rows = candidates.get(index, [])
        if store is not None:
            ref = store.get_ref_doc_info(f"pdf-{digest}-{index}")
            if ref:
                rows = []
                for node in store.get_nodes(ref.node_ids, raise_error=False):
                    info = node.metadata
                    if (
                        info.get("page_index") == index and info.get("page_status") == "searchable"
                        and all(info.get(k) == meta.get(k) for k in (
                            "document_key", "source_digest", "parser_signature", "source_schema_version"
                        ))
                    ):
                        neighbor = copy(anchor)
                        neighbor.node = node
                        neighbor.score = None
                        rows.append(neighbor)
        return _page_hit(rows) if rows else None

    return get, candidates.keys()


def _pieces(hits, target, storage_dir):
    """从题干向后取有延续依据的相邻页，另接同号解答，遇到新题或章节即截断。"""
    kind, number = target
    answer = ("解析", number)
    get, indices = _pages(hits, storage_dir)
    pages = {}

    def page(i):
        if i not in pages:
            hit = get(i)
            if hit is None:
                return None
            # 用逐字符等长转换以便按原文位置裁剪，避免 NFKC 展开上标、连字和公式。
            text = hit.node.text.translate(_PUNCTUATION)
            pages[i] = hit, text, _marks(text, kind)
        return pages[i]

    stems, solutions = [], []
    # 仅查看题号所在页、临近续页和同号解答。即使续页没有检索分数也可按物理页取回。
    look_at = set()
    for hit in hits:
        index = hit.node.metadata.get("page_index")
        if type(index) is not int:
            look_at.update(indices)
            continue
        normalized = _normal(hit.node.text)
        for _, tag, end in _marks(normalized, kind):
            if tag == answer or _starts(tag, target):
                look_at.add(index)
                if tag == answer or _CONTINUED.match(normalized[end:]):
                    look_at.update(range(max(0, index - _MAX_PAGES + 1), index))
                else:
                    look_at.update(range(index + 1, index + _MAX_PAGES))
    for i in sorted(look_at):
        if not (row := page(i)):
            continue
        for pos, tag, end in row[2]:
            if tag == answer:
                solutions.append((i, pos))
            elif _starts(tag, target) and not _CONTINUED.match(row[1][end:]):
                stems.append((i, pos))
    if len(stems) > 1 or len(solutions) > 1:
        return None
    if not stems and (kind != "解析" or not solutions):
        return []
    selected = {}
    included = {}
    for index, start in stems + solutions:
        if start < included.get(index, 0):
            continue
        previous = ""
        for i in range(index, index + _MAX_PAGES):
            if not (row := page(i)):
                break
            hit, text, marks = row
            left = start if i == index else 0
            stop = len(text)
            for pos, tag, end in marks:
                if pos < left or (pos == left and i == index):
                    continue
                if tag == answer or (
                    _starts(tag, target) and _CONTINUED.match(text[end:])
                ):
                    continue
                stop = pos
                break
            body = text[left:stop].strip()
            if not body:
                break
            if i > index and not (
                _OPEN.search(previous) or _LEAD.match(body) or _SOLUTION.match(body)
                or _BACK_REFERENCE.search(body.splitlines()[0][:50])
                or _linked_continuation("\n".join(p.node.text for p in selected.values()), body)
                or any(pos < stop and (tag == answer or _starts(tag, target))
                       for pos, tag, _ in marks)
            ):
                break
            clipped = hit.node.text[left:stop].strip()
            if i in selected:
                # 同页先列多道题，再集中给答案。只拼回相同题号的区段。
                clipped = selected[i].node.text + "\n\n" + clipped
            included[i] = stop
            original = next((h for h in hits if h.node.metadata.get("page_index") == i
                             and h.node.text == clipped), None)
            selected[i] = original or _excerpt(hit, clipped)
            previous = body
            if stop < len(text):
                break
    if not stems and selected:
        for i, hit in selected.items():
            selected[i] = _excerpt(hit, hit.node.text, exercise_incomplete=True)
    if kind == "解析" and not solutions and not any(
        _SOLUTION.search(_normal(hit.node.text)) for hit in selected.values()
    ):
        return []
    ordered = sorted(selected)
    if kind == "解析" and solutions:
        ordered.sort(key=lambda i: i != solutions[0][0])
    return [selected[i] for i in ordered]


def exercise_spans(
    query: str, hits: list[Any], storage_dir: Path, raw_root: Path,
    document_keys: list[str] | None, top_k: int,
) -> list[Any] | None:
    """None 表示普通检索，[] 表示题号缺失或歧义。输入限定为 current_hits 已核验的候选。"""
    target = exercise_intent(query)
    if target is None:
        return None
    groups = defaultdict(list)
    keys = None if document_keys is None else {k.replace("\\", "/") for k in document_keys}
    for hit in hits:
        meta = hit.node.metadata
        key = meta.get("document_key")
        if not key and meta.get("file_path"):
            try:
                key = Path(meta["file_path"]).resolve().relative_to(raw_root.resolve()).as_posix()
            except (OSError, ValueError):
                continue
        if not key or (keys is not None and key not in keys) or meta.get("visual_asset_id"):
            continue
        groups[key, meta.get("source_digest"), meta.get("parser_signature")].append(hit)
    result = []
    for rows in groups.values():
        if not any(
            _starts(tag, target) or tag == ("解析", target[1])
            for hit in rows for _, tag, _ in _marks(_normal(hit.node.text), target[0])
        ):
            continue
        parts = _pieces(rows, target, storage_dir)
        if parts is None or (parts and result):
            return []
        if parts:
            result = parts
    if result:
        pages = sorted(h.node.metadata["page_index"] for h in result
                       if type(h.node.metadata.get("page_index")) is int)
        texts = [_normal(h.node.text) for h in result]
        missing_answer = bool(re.search(r"答案|解答|解析|完整", query)) and not any(
            _SOLUTION.search(t) or any(tag == ("解析", target[1]) for _, tag, _ in _marks(t, target[0]))
            for t in texts
        )
        visuals = [h.node.metadata.get("visual_status") == "present" for h in result]
        review = [present or bool(_FIGURE.search(t)) for present, t in zip(visuals, texts)]
        # 图号只提示需要核对。只有已定位的图像或矢量页才可作配图候选。
        reason = missing_reason(query, "\n".join(texts), has_figure=any(visuals))
        incomplete = (
            len(result) > top_k or len(result) >= _MAX_PAGES or missing_answer
            or reason is not None
            or any(b - a > 1 for a, b in zip(pages, pages[1:]))
            or bool(_OPEN.search(texts[-1]))
        )
        for i, hit in enumerate(result):
            flags = {}
            if review[i]:
                flags["requires_page_review"] = True
            if incomplete:
                flags["exercise_incomplete"] = True
                if reason:
                    flags["missing_reason"] = reason
            if flags:
                result[i] = _excerpt(hit, hit.node.text, **flags)
    return result[:top_k]
