"""在已选 PDF 的活动文字索引内按题型、题号或原题干定位。"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any

from .exercise_lookup import _normal, _number, _scoped_pages, missing_reason
from .exercise_spans import _LEAD, _OPEN, _linked_continuation
from .page_table_evidence import page_table_notice
from .retrievers import _cache_index_build, _scope_documents

_NUM = r"(?:\d{1,4}|[一二两三四五六七八九十百零〇]{1,6})"
_KIND = r"(?:算法设计|程序设计|综合应用|填空|(?:单项|多项|不定项)?选择|单选|多选|简答|计算|判断|应用|综合|证明|论述|解答)题"
_KIND_QUERY = re.compile(_KIND)
_ORDINAL = re.compile(rf"第({_NUM})题|题号[:为]?({_NUM})|{_KIND}(?:第)?({_NUM})(?![\d一二三四五六七八九十百页頁问.-])")
_SUBQUERY = re.compile(rf"(?:第)?\(?({_NUM})\)?(?:小问|小题|问)|题(?:的)?(?:第)?\(({_NUM})\)")
_SECTION = re.compile(
    rf"^(?:得分[:_]*)?(?:(?:第?{_NUM}(?:部分|大题|[、.。:])?|\({_NUM}\))[、.。:]?)?"
    rf"[【\[]?({_KIND})[】\]]?"
)
_ITEM = re.compile(rf"^(?:第({_NUM})题[、.。:]?|(\d{{1,4}})(?:[、。:]|[.](?!\d)|\)))")
_PAREN = re.compile(r"^\((\d{1,3})\)")
# f(1)、A(2) 与 (3)=... 是表达式的一部分，不构成小问边界。
_SUB = re.compile(rf"(?<![A-Za-z0-9_.])\(\s*({_NUM})\s*\)(?!\s*[=+*/×÷^<>-])|第\s*({_NUM})\s*(?:小问|小题|问)")
_END = re.compile(r"^(?:参考答案|答案与解析|答题卡|附录|第[一二三四五六七八九十\d]+[章节]|[一二三四五六七八九十]+[、.]\D)")
_FOOTER = re.compile(r"^(?:[-—]?\d+[-—]?|第?\d+页(?:[,，]?共\d+页)?|\d+/\d+)$")
_OPTION = re.compile(r"(?<![A-Za-z])(?:\(([A-D])\)|([A-D])(?:[.、。:)]|\s+))")
_TRANSLATE = str.maketrans("（）．：ＡＢＣＤ０１２３４５６７８９", "().:ABCD0123456789")


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", _normal(text))


def _kind(name: str) -> str:
    return {"单项选择题": "单选题", "多项选择题": "多选题"}.get(name, name)


def _kind_matches(want: str, have: str) -> bool:
    return not want or want == have or (
        want == "选择题" and have in {"单选题", "多选题", "不定项选择题"}
    )


def _ordinal(query: str) -> list[int]:
    return [_number(m[1] or m[2] or m[3]) for m in _ORDINAL.finditer(query)]


def question_request(query: str) -> bool:
    """有题号或需要页表作答时，页码是核对条件，不能直接取整页替代题目。"""
    return bool(_ordinal(_compact(query))) or page_table_notice(query, "") is not None


@dataclass
class _Question:
    kind: str
    number: int
    lines: list[tuple[int, str]] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(line for _, line in self.lines)

    def parts(self, sub: int | None) -> dict[int, str]:
        """小问只带公共题干和指定段落，保留每段文字原来的物理页。"""
        pages: dict[int, list[str]] = defaultdict(list)
        active = None
        found = sub is None
        for page, line in self.lines:
            if sub is None:
                pages[page].append(line)
                continue
            pos = 0
            for mark in _SUB.finditer(line.translate(_TRANSLATE)):
                if (active is None or active == sub) and mark.start() > pos:
                    pages[page].append(line[pos:mark.start()])
                active = _number(mark[1] or mark[2])
                found |= active == sub
                pos = mark.start()
            if active is None or active == sub:
                pages[page].append(line[pos:])
        if not found:
            return {}
        return {p: text for p, lines in pages.items() if (text := "\n".join(lines).strip())}


def _lines(text: str):
    # PDF 可能把下一题排在最后一个选项的同一行。数字表格的列间空白必须保留。
    boundary = rf"(?=第\s*{_NUM}\s*题|\d{{1,4}}[、．.](?!\d))"
    for line in text.splitlines():
        options = _OPTION.search(line.translate(_TRANSLATE))
        gap = r"\s+" if options else r"\s{2,}"
        split = r"(?:(?<=[。？！?！;；])\s*|" + gap + ")" + boundary
        if options:
            # 末项后还可能接“18：”或“18）”。避开时刻、比值和运算符后的数字。
            split += r"|(?<=[\w.．。！?？])\s+(?=\d{1,4}(?:[：:](?!\s*\d)|[）)]))"
        for piece in re.split(split, line):
            raw = piece.strip().lstrip("#* ").strip()
            if raw and not _FOOTER.fullmatch(_normal(raw)):
                yield raw


def collect_questions(pages: dict[int, str]) -> list[_Question]:
    """仅接管分题型的试卷。教材的章题号、独立例题与解析仍走原有路径。"""
    questions = []
    kind = ""
    parenthesized = False
    current = None
    previous = 0
    for page, text in sorted(pages.items()):
        if page != previous + 1:
            current, kind = None, ""
        previous = page
        for position, raw in enumerate(_lines(text)):
            compact = _compact(raw)
            section = _SECTION.match(compact)
            if section:
                label = _kind(section[1])
                tail = compact[section.end():].lstrip(":、")
                continued = label == kind and (
                    tail.startswith(("续", "(续")) or (position == 0 and not tail)
                )
                if not continued:
                    kind, current, parenthesized = label, None, False
                if not _ITEM.match(tail):
                    continue
                # 同一行的“计算题 第1题 …”以题号开头计入正文。
                start = section.end()
                # 从紧凑标题映射回原文，避免丢掉题干中的空格或上标。
                offset = next((m.end() for i, m in enumerate(re.finditer(r"\S", raw), 1)
                               if i == start), len(raw))
                raw = raw[offset:].lstrip(" ：:、")
                compact = tail
            if not kind:
                continue
            if _END.match(compact):
                kind, current = "", None
                continue
            # 仅在上行数字串以分隔符收尾、下行仍是数字串时接续。真实同号题仍分别保留。
            if (current is not None and re.match(r"^\d+[、,]\d", compact)
                    and re.search(r"\d+[、,]\d+[、,]$", _compact(current.lines[-1][1]))):
                current.lines.append((page, raw))
                continue
            mark = _ITEM.match(raw.translate(_TRANSLATE)) or _ITEM.match(compact)
            paren = _PAREN.match(compact) if (current is None or parenthesized) else None
            if mark or paren:
                parenthesized = bool(paren)
                number = _number((mark[1] or mark[2]) if mark else paren[1])
                current = _Question(kind, number)
                questions.append(current)
            elif current is None:
                continue
            elif current.lines[-1][0] != page:
                # 新页缺少续题标记时沿用原有未完句规则，同时识别续页选项、小问。
                if not (_OPTION.match(raw.translate(_TRANSLATE)) or _SUB.match(compact)
                        or _LEAD.match(compact) or _OPEN.search(_compact(current.lines[-1][1]))
                        or _linked_continuation(current.lines[-1][1], raw)):
                    current = None
                    continue
            current.lines.append((page, raw))
    return questions


def _plain(text: str) -> str:
    return re.sub(r"[\W_]", "", _normal(text)).casefold()


def _stem_matches(query: str, questions: list[_Question]) -> list[_Question]:
    """只认连续题干。术语相似、共享页号或相同数值均不构成同一道题。"""
    text = re.sub(r"^(?:请|帮我|讲解|解释|一下|查找|请问|这道题|原题)+", "", _plain(query))
    if len(text) < 6:
        return []
    matches = []
    for q in questions:
        stem = _OPTION.split(q.text.translate(_TRANSLATE), 1)[0]
        body = _plain(_ITEM.sub("", _compact(stem), count=1))
        if text in body or (len(body) >= 8 and body in text):
            matches.append(q)
    return matches


def _missing_options(question: _Question) -> bool:
    if not _kind_matches("选择题", question.kind):
        return False
    text = question.text.translate(_TRANSLATE)
    options = list(_OPTION.finditer(text))
    labels = "".join(m[1] or m[2] for m in options)
    expected = "ABC" if re.search(r"[三3]选一|[三3]个选项", text) else "ABCD"
    if expected not in labels:
        return True
    start = labels.index(expected)
    for i in range(start, start + len(expected)):
        end = options[i + 1].start() if i + 1 < len(options) else len(text)
        if not text[options[i].end():end].strip(" \t\n。.:、"):
            return True
    return False


def select_question(
    query: str, questions: list[_Question], page: int | None,
) -> tuple[_Question | None, dict[int, str], str | None]:
    """供纯文本调用方使用。缺少条件时不返回题目正文。"""
    question, parts, reason = _locate_question(query, questions, page)
    return (None, {}, reason) if reason else (question, parts, None)


def _locate_question(
    query: str, questions: list[_Question], page: int | None,
) -> tuple[_Question | None, dict[int, str], str | None]:
    """只在唯一定位后保留题目所在页。此时还不能把文字用作答案依据。"""
    text = _compact(query)
    numbers = _ordinal(text)
    kinds = {_kind(m[0]) for m in _KIND_QUERY.finditer(text)}
    table = page_table_notice(query, "")
    if numbers and (len(set(numbers)) > 1 or len(kinds) > 1 or re.search(r"\d题?[至到、~]\d", text)):
        return None, {}, "quiz_ambiguous"
    if numbers:
        kind = next(iter(kinds), "")
        matches = [q for q in questions if q.number == numbers[0] and _kind_matches(kind, q.kind)]
        if not matches:
            if table:
                return None, {}, "page_table"
            if questions or kind or page is not None:
                return None, {}, "quiz_missing"
            # 无分题型结构的教材交回原有例题、习题路径。
            return None, {}, None
    else:
        matches = _stem_matches(query, questions)
        if not matches:
            if table:
                return None, {}, "page_table"
            # 点名单题却未唯一找到时，避免将整卷相似片段当作已定位的题目。
            if re.search(r"这道题|该题|本题|题干|下列.{0,60}(?:正确|错误|哪)", text):
                return None, {}, "quiz_missing"
            if questions and re.search(r"哪[个一项种]|选出|第几个选项|[（(][）)]", text):
                return None, {}, "quiz_missing"
            return None, {}, None

    if page is not None:
        matches = [q for q in matches if any(p == page for p, _ in q.lines)]
        if not matches:
            return None, {}, "quiz_page"
    if len(matches) != 1:
        return None, {}, "quiz_ambiguous"
    question = matches[0]
    subnumbers = {_number(m[1] or m[2]) for m in _SUBQUERY.finditer(text)}
    if len(subnumbers) > 1:
        return None, {}, "quiz_ambiguous"
    parts = question.parts(next(iter(subnumbers), None))
    if not parts:
        return None, {}, "quiz_subpart"
    if _missing_options(question):
        return question, parts, "quiz_options"
    body = "\n".join(parts.values())
    if reason := missing_reason(query, body, has_figure=False, numbered=True):
        return question, parts, reason
    return question, parts, None


@_cache_index_build
def _indexed_questions(index: Any, key: str):
    """按已加载的索引实例复用分题结果。不同文件、工作区或换版不会共享题目。"""
    from llama_index.core.schema import NodeWithScore
    from deeptutor.services.rag.source_pages import SOURCE_SCHEMA_VERSION

    from .exercise_spans import _page_hit

    nodes = _scope_documents(index, lambda meta: meta.get("document_key") == key)
    grouped = defaultdict(list)
    identities = set()
    for node in nodes.values():
        meta = node.metadata
        i = meta.get("page_index")
        if (type(i) is not int or i < 0 or meta.get("visual_asset_id")
                or meta.get("source_schema_version") != SOURCE_SCHEMA_VERSION):
            continue
        identities.add((meta.get("source_digest"), meta.get("parser_signature")))
        if meta.get("page_status") == "searchable":
            grouped[i + 1].append(NodeWithScore(node=node))
    if len(identities) != 1:
        return [], None
    pages = {i: _page_hit(group).node.text for i, group in grouped.items()}
    return collect_questions(pages), identities.pop()


def _incomplete(query: str, reason: str) -> dict[str, Any]:
    # 下游 verified_answer 仅接受预先定义的提示，不透传检索文本作错误指令。
    return {
        "query": query, "provider": "llamaindex", "retrieval_method": "quiz_exact",
        "content": "", "answer": "", "sources": [], "evidence_status": "insufficient",
        "exercise_status": [{"status": "incomplete", "missing_reason": reason}],
    }


def lookup_quiz(
    query: str, kb_dir: Path, storage_dir: Path, key: str, page: int | None = None,
) -> dict[str, Any] | None:
    from deeptutor.services.rag.source_visuals import page_reference, source_file

    from .storage import _cached_index

    key = key.replace("\\", "/")
    if page is None:
        page = page_reference(query)
        # 中文页码只约束按题查询，保留结构化页码的优先级。
        if page is None and _ordinal(_compact(query)):
            if hint := re.search(rf"第({_NUM})[页頁](?![表框])", _compact(query)):
                page = _number(hint[1])
    # 不改写章题号或已有的例题、习题路径。
    if re.search(r"(?:例题?|习题|思考题)\s*\d|第[一二三四五六七八九十\d]+章", _compact(query)):
        return _incomplete(query, "page_table") if page_table_notice(query, "") else None
    if not question_request(query) and len(_plain(query)) < 6:
        return None
    path = source_file(kb_dir, key)
    catalog_path = storage_dir / "source_pages.json"
    if not catalog_path.is_file():
        return _incomplete(query, "quiz_missing") if question_request(query) else None
    questions, identity = _indexed_questions(_cached_index(storage_dir), key)
    question, parts, reason = _locate_question(query, questions, page)
    if question is None and reason is None:
        return None
    # 即使返回的是澄清提示也要防止用陈旧版本推断题号和题型。
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    pages = _scoped_pages(path, key, catalog)
    if not pages or any(
        (row["source_digest"], row["parser_signature"]) != identity for row in pages.values()
    ):
        return {"provider": "llamaindex", "sources": [], "needs_reindex": True,
                "answer": "", "content": ""}
    if page is not None and page not in pages:
        return _incomplete(query, "quiz_page_range")
    if reason and not question:
        return _incomplete(query, reason)
    if not question or not parts or not parts.keys() <= pages.keys() or any(
        pages[p].get("page_status") != "searchable" for p in parts
    ):
        return _incomplete(query, "quiz_missing")
    if reason:
        result = _incomplete(query, reason)
        # 只提供原题确实占用的页。图片可能未被解析，不能推测下一页属于本题。
        result["review_pages"] = {
            "document_key": key,
            "source_digest": identity[0],
            "page_indices": [pages[p]["page_index"] for p in sorted(parts)],
        }
        return result
    title = f"{path.name}｜{question.kind}第{question.number}题"
    sources = [
        {
            **pages[p], "source": key, "title": title, "page": p,
            "chunk_id": f"quiz-{identity[0][:20]}-{question.kind}-{question.number}-{p}",
            "score": 1.0, "exercise_kind": question.kind, "question_number": question.number,
            "content": piece[:200], "evidence_text": piece[:6000],
        }
        for p, piece in parts.items()
    ]
    text = f"【{title}】\n" + "\n".join(parts.values())
    return {
        "query": query, "provider": "llamaindex", "retrieval_method": "quiz_exact",
        "exercise_status": [{"status": "found", "question": question.number}],
        "answer": text, "content": text, "sources": sources,
    }
