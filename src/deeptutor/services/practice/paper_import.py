"""已开放试卷的内存拆题预览。只提取原有文字，缺失项交给录入者核对。"""

from __future__ import annotations

from collections import Counter
import csv
import io
from pathlib import Path
import re
from threading import Lock

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 100
MAX_ITEMS = 200
_MAX_TEXT = 500_000
_MAX_FIELD = 20_000
_PDF_LOCK = Lock()
_LABELS = {
    "number": ("题号", "编号", "序号", "no", "no."),
    "kind": ("题型", "类型", "type", "question_type"),
    "points": ("分值", "分数", "满分", "score", "marks"),
    "chapter": ("章节", "章"),
    "topic": ("考点", "知识点"),
    "question": ("题干", "题目", "问题", "stem"),
    "answer": ("答案", "参考答案", "正确答案", "correct_answer"),
    "explanation": ("解析", "解答", "分析", "答案解析", "评分参考", "solution"),
    "page": ("页码", "起始页", "来源页", "原页", "page_no"),
}
_COLUMNS = {name: key for key, names in _LABELS.items() for name in (key, *names)}
_COLUMNS.update({"选项": "options", "options": "options", **{c: c for c in "abcdef"}})
_START = re.compile(r"^(?:第\s*(\d{1,3})\s*题\s*[：:、.．]?|(\d{1,3})\s*(?:[.．:：](?!\d)|、))\s*")
_KIND = r"(?:(?:单项?|多项?)选择|单选|多选|选择|填空|判断|计算|证明|简答|解答|综合应用|综合)题"
_SECTION = re.compile(
    rf"^(?:[一二三四五六七八九十]+\s*[.．、:：]\s*)?[【\[]?({_KIND})[】\]]?"
    r"(?=$|[（(:：，,。 ]|本|第|共|每)"
)
_SCORE = r"(\d{1,3}(?:\.\d{1,2})?)\s*分"
_EACH = re.compile(r"每(?:小)?题\s*(?:各|为)?\s*" + _SCORE)
_POINTS = r"[（(【\[]\s*(?:本(?:小)?题)?\s*(?:满分|分值)?\s*" + _SCORE + r"\s*[)）】\]]"
_FIRST_POINTS = re.compile("^" + _POINTS)
_LAST_POINTS = re.compile(_POINTS + "$")
_LABEL = re.compile(
    r"^(?:【([^】]{1,5})】|\[([^\]]{1,5})\]|(题型|分值|章节|考点|知识点|答案|参考答案|正确答案|解析|解答|答案解析|评分参考)\s*[:：])"
)
_APPENDIX = re.compile(
    r"^(?:答案|[【\[]?(?:参考答案|(?:参考)?答案[与及和、]?(?:解析|解答|评分标准))[】\]]?)[:：]?$"
)
_INLINE = re.compile(
    r"(?=【(?:参考答案|正确答案|答案|解析|评分参考)】|(?<=[\s。！？；])(?:参考答案|正确答案|答案|解析|评分参考)\s*[:：])"
)
_COMPACT = re.compile(r"(\d{1,3})[、.．]\s*([A-F]{1,6})\s*")
_FOOTER = re.compile(
    r"^(?:第\s*\d+\s*页(?:\s*(?:[,，/（(]\s*)?共\s*\d+\s*页[）)]?)?|[-—]+\s*\d+\s*[-—]+)$"
)
_OPTIONS = re.compile(r"(?:^|\s)[A-D]\s*[.．、:：)]", re.M)


def _utf8(content: bytes) -> str:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("请将文件另存为 UTF-8 编码后重试。") from None
    if "\x00" in text:
        raise ValueError("文件含无法识别的字符，请检查格式。")
    if len(text) > _MAX_TEXT:
        raise ValueError("试卷文字超过 50 万字，请按试卷拆分。")
    return text


class _PDFInputError(ValueError):
    """可安全展示的文件校验错误。"""


def _pdf_text(content: bytes) -> list[str]:
    if not content.lstrip().startswith(b"%PDF-"):
        raise ValueError("无法识别 PDF 文件。")
    try:
        import pymupdf
    except ImportError:
        raise ValueError("本机尚未安装 PDF 文字解析组件，可改用 TXT 或 CSV。") from None
    pages = []
    size = 0
    try:
        # 不让上传的文件名参与打开路径。串行访问本模块的 PDF 解析器。
        with _PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as doc:
            if doc.needs_pass:
                raise _PDFInputError("无法读取加密试卷，请选择可直接打开的 PDF。")
            if not 1 <= doc.page_count <= MAX_PAGES:
                raise _PDFInputError("每份 PDF 限 1 至 100 页，请检查页数。")
            for page in doc:
                text = page.get_text("text", sort=True)
                size += len(text)
                if size > _MAX_TEXT:
                    raise _PDFInputError("PDF 文字超过 50 万字，请按试卷拆分。")
                pages.append(text)
    except _PDFInputError:
        raise
    except Exception:
        raise ValueError("无法读取 PDF 文字，请检查文件或改用 TXT。") from None
    if not any(p.strip() for p in pages):
        raise ValueError("PDF 没有可提取的文字，扫描件请先在本地识别或手工录入。")
    return pages


def _csv_items(text: str, warnings: list[str]) -> list[dict]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    header = next(reader, [])
    fields = [_COLUMNS.get(name.strip().lower()) for name in header]
    if not 1 <= len(fields) <= 32 or "question" not in fields:
        raise ValueError("CSV 需包含题干或 question 表头，且不超过 32 列。")
    known = [key for key in fields if key]
    if len(set(known)) != len(known):
        raise ValueError("CSV 有重复含义的表头，请每个字段只保留一列。")
    if None in fields:
        warnings.append("已忽略不认识的 CSV 列，请核对题干和选项是否齐全。")
    items = []
    for row in reader:
        if not any(x.strip() for x in row):
            continue
        if len(row) != len(header):
            raise ValueError(f"CSV 第 {reader.line_num} 行列数与表头不一致，含逗号的文字请加双引号。")
        if len(items) >= MAX_ITEMS:
            raise ValueError("每份试卷最多 200 题。")
        values = {k: v.strip() for k, v in zip(fields, row) if k}
        item = {k: values.get(k, "") for k in _LABELS}
        options = [values.get("options", "")]
        options.extend(f"{c.upper()}. {values[c]}" for c in "abcdef" if values.get(c))
        item["question"] = "\n".join(filter(None, [item["question"], *options]))
        if not values["question"] and any(options):
            if len(warnings) < 5:
                warnings.append(f"CSV 第 {reader.line_num} 行仅有选项，请补充题干。")
        item["page"] = item["page"] or "1"
        if not re.fullmatch(r"\d{1,3}", item["page"]) or not 1 <= int(item["page"]) <= MAX_PAGES:
            raise ValueError(f"CSV 第 {reader.line_num} 行页码应为 1 至 100 的整数。")
        item["page"] = int(item["page"])
        items.append(item)
    return items


def _lines(text: str):
    for raw in text.splitlines():
        line = raw.strip()
        if len(line) > _MAX_FIELD:
            raise ValueError("单行文字过长，请检查拆题格式。")
        if not line or _FOOTER.fullmatch(line):
            continue
        for part in _INLINE.split(line):
            if part.strip():
                yield part.strip()


def _numbered_items(pages: list[str], warnings: list[str]) -> list[dict]:
    items: list[dict] = []
    by_number: dict[str, dict | None] = {}
    current = None
    column = "question"
    section = score = ""
    solutions = False
    answer_header = False
    unmatched = False
    steps = False
    for page, text in enumerate(pages, 1):
        for line in _lines(text):
            if answer_header:
                # 独占一行的“参考答案：”后面可能是一道题的答案，也可能是全卷答案表。
                numbered = _START.match(line)
                if numbered and (numbered[1] or numbered[2]) in by_number:
                    solutions = True
                answer_header = False
            if _APPENDIX.fullmatch(line):
                if current and line.rstrip("：:") in {"答案", "参考答案"}:
                    column = "answer"
                    answer_header = True
                    continue
                solutions = True
                current = None
                continue
            if solutions and _COMPACT.sub("", line) == "":
                for number, value in _COMPACT.findall(line):
                    current = by_number.get(number)
                    if current is None:
                        unmatched = True
                    else:
                        current["answer"].append(value)
                column = "answer"
                continue
            heading = _SECTION.match(line)
            if heading:
                current = None
                section = heading[1]
                each = _EACH.search(line)
                score = each[1] if each else ""
                continue
            marker = _START.match(line)
            if marker:
                number = marker[1] or marker[2]
                body = line[marker.end():].strip()
                # 解析里的步骤编号常从 1 重新开始，不能凭这一点新建待计分题。
                if (
                    not solutions and current and column != "question" and marker[2]
                    and (number in by_number or steps)
                    and not (_FIRST_POINTS.match(body) or _LAST_POINTS.search(body))
                    and "？" not in body and "?" not in body
                ):
                    if not steps:
                        warnings.append("解析中另有编号，已按解题步骤保留，请核对分段。")
                    steps = True
                    current[column].append(line)
                    continue
                steps = False
                line = body
                if solutions:
                    current = by_number.get(number)
                    if current is None:
                        unmatched = True
                        continue
                    column = "answer"
                else:
                    if len(items) >= MAX_ITEMS:
                        raise ValueError("每份试卷最多 200 题。")
                    kind = section
                    prefix = _LABEL.match(line)
                    if prefix:
                        title = next(g for g in prefix.groups() if g)
                        if re.fullmatch(_KIND, title):
                            kind = title
                            line = line[prefix.end():].lstrip("：: ")
                    points = _FIRST_POINTS.match(line) or _LAST_POINTS.search(line)
                    if points:
                        line = (line[:points.start()] + line[points.end():]).strip()
                    current = {
                        "number": number, "kind": kind, "page": page,
                        "points": points[1] if points else score, "chapter": "", "topic": "",
                        "question": [], "answer": [], "explanation": [],
                    }
                    items.append(current)
                    by_number[number] = current if number not in by_number else None
                    column = "question"
            if current is None or not line:
                continue
            label = _LABEL.match(line)
            if label:
                name = next(g for g in label.groups() if g)
                key = _COLUMNS.get(name)
                rest = line[label.end():].lstrip("：: ")
                if key in {"answer", "explanation"}:
                    column = key
                    line = rest
                elif not solutions and key in {"kind", "chapter", "topic", "points"}:
                    current[key] = rest
                    continue
                elif not solutions and re.fullmatch(_KIND, name):
                    current["kind"] = name
                    line = rest
            if line:
                current[column].append(line)
    for item in items:
        for key in ("question", "answer", "explanation"):
            item[key] = "\n".join(item[key])
    if unmatched:
        warnings.append("部分答案的题号重复或未找到对应题干，未自动关联，请手工核对。")
    return items


def preview_paper(filename: str, content: bytes) -> dict:
    """只预览已开放文件。调用方在读入内容前执行工作区和封存检查。"""
    if not content or len(content) > MAX_BYTES:
        raise ValueError("请选择非空且不超过 10 MiB 的试卷。")
    suffix = Path(filename).suffix.lower()
    warnings: list[str] = []
    if suffix == ".csv":
        try:
            items = _csv_items(_utf8(content), warnings)
        except csv.Error:
            raise ValueError("CSV 引号或字段长度有误，请检查格式。") from None
        count = max((row["page"] for row in items), default=1)
    elif suffix in {".pdf", ".txt"}:
        pages = _pdf_text(content) if suffix == ".pdf" else _utf8(content).split("\f")
        count = len(pages)
        if count > MAX_PAGES:
            raise ValueError("每份试卷最多 100 页。")
        if suffix == ".pdf":
            empty = [str(i) for i, text in enumerate(pages, 1) if not text.strip()]
            if empty:
                warnings.append("以下页没有可提取的文字，请补录：" + "、".join(empty))
            warnings.append("PDF 仅提取文字，请核对原页中的公式、图表、选项和阅读顺序。")
        items = _numbered_items(pages, warnings)
    else:
        raise ValueError("仅支持 UTF-8 CSV、TXT 或带文字层的 PDF。")
    if not items:
        raise ValueError("没有识别到试题。请核对 CSV 数据或在题目行首使用“1.”“2、”“第3题”等题号。")
    missing: Counter = Counter()
    numbers = set()
    repeated = False
    long_fields = set()
    for item in items:
        raw = item["points"]
        match = re.fullmatch(r"(\d{1,3}(?:\.\d{1,2})?)\s*分?", raw)
        item["points"] = float(match[1]) if match else 0.0
        if item["points"] > 150 or item["points"] % 0.5:
            item["points"] = 0.0
        if not item["kind"] and len(_OPTIONS.findall(item["question"])) >= 2:
            item["kind"] = "选择题"
        for key, names in _LABELS.items():
            if not item[key]:
                missing[names[0]] += 1
            if isinstance(item[key], str):
                if len(item[key]) > _MAX_FIELD:
                    raise ValueError("单个字段超过 2 万字，请检查题号和分段。")
                limit = 6000 if key in {"question", "answer", "explanation"} else 80
                if len(item[key]) > (20 if key == "number" else limit):
                    long_fields.add(names[0])
        if item["number"]:
            repeated |= item["number"] in numbers
            numbers.add(item["number"])
    if repeated:
        warnings.append("题号有重复，请核对分段并调整为全卷唯一的编号。")
    if long_fields:
        warnings.append("部分字段超过保存限制，请检查分段或精简：" + "、".join(sorted(long_fields)))
    if missing:
        warnings.append("待补齐或核对：" + "、".join(f"{k} {n} 题" for k, n in missing.items()) + "。")
    return {"items": items, "warnings": warnings, "pages": count}
