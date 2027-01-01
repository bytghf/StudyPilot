"""将已解封且核对过的试卷排成 A4 试卷或独立解析。所有内容按纯文本处理。"""

from __future__ import annotations

from dataclasses import dataclass
from .paper_diagrams import diagram, draw_diagram
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from io import BytesIO
from itertools import groupby
import os
from pathlib import Path
import re
from threading import Lock
import unicodedata

_SUBJECT = {"408": "408 计算机学科专业基础", "math1": "数学一", "math2": "数学二"}
_WIDTH, _HEIGHT = 210 * 72 / 25.4, 297 * 72 / 25.4
_LEFT = 54
_INNER = _WIDTH - 2 * _LEFT
_TOP, _END = 74, _HEIGHT - 64
_INK, _MUTED, _BLUE, _TEAL, _RULE = "#142031", "#46586E", "#153F67", "#08685E", "#B6C3D1"
_WORK = Lock()
_LABEL = re.compile(
    r"(?m)【(?:参考答案|标准答案|答案|解析|题解|答案与解析)】|"
    r"^[ \t　]*(?:参考答案|标准答案|正确答案|答案|解析|题解|答案与解析)[ \t　]*[:：]"
)


# 仅标记排版边界，不校验地址或改写题面。长路径只从首字符开始匹配。
_KEEP_TOGETHER = re.compile(
    r"(?<![0-9.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?:/[0-9]{1,2})?(?![0-9/])"
    r"|[（(]\s*(?:(?:各|共|满分)\s*)?[0-9]+(?:\.[0-9]+)?\s*分\s*[）)]"
    r"|(?<![A-Za-z0-9-])[A-Z](?:-[A-Z])+(?![A-Za-z0-9-])"
)


def _text(value, limit=300_000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("题面或解析不完整，或内容过长，请核对后再导出。")
    text = value.strip().replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    if any(c != "\n" and (unicodedata.category(c).startswith("C") or c == "\ufffd")
           for c in text):
        raise ValueError("试卷中有控制符或损坏字符，请校对后再导出。")
    return text


def _points(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("分值必须为正数。") from None
    if not number.is_finite() or not Decimal("0.001") <= number <= 200_000:
        raise ValueError("分值超出可打印范围，请核对。")
    if number != number.quantize(Decimal("0.001")):
        raise ValueError("分值最多保留三位小数。")
    return number


def _fmt(points):
    return format(points.normalize(), "f")


def _review(paper, solutions):
    if not isinstance(paper, dict) or paper.get("sealed"):
        raise ValueError("试卷不存在或仍处于封存状态。")
    year, subject, items = paper.get("year"), paper.get("subject"), paper.get("items")
    if subject not in _SUBJECT or not isinstance(year, int) or not 1980 <= year <= 2100:
        raise ValueError("请核对卷种和年份。")
    title = _text(paper.get("title"), 160).replace("\n", " ")
    if not isinstance(items, list) or not 1 <= len(items) <= 200:
        raise ValueError("一次应导出 1 至 200 道题。")
    total = _points(paper.get("total"))
    seen, ready = set(), []
    size = 0
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("题目结构无效。")
        num = _text(item.get("number"), 24)
        kind = _text(item.get("kind"), 80)
        if num in seen or "\n" in num + kind:
            raise ValueError("题号重复或题号、题型中包含换行。")
        seen.add(num)
        points = _points(item.get("points"))
        if points > 1000:
            raise ValueError("单题超过 1000 分，请核对。")
        question = _text(item.get("question"))
        if _LABEL.search(question):
            raise ValueError(f"第 {num} 题题干中可能夹有答案或解析，请分开保存。")
        # 试卷路径不取答案、解析、标签、记录编号等非题面字段。
        answer = detail = ""
        if solutions:
            if not (item.get("answer") and item.get("explanation")):
                raise ValueError(f"第 {num} 题缺少答案或解析，请补齐后再导出解析。")
            answer = _text(item["answer"])
            detail = _text(item["explanation"])
        size += len(question) + len(answer) + len(detail)
        if size > 300_000:
            raise ValueError("待打印内容超过 30 万字，请分卷导出。")
        ready.append((num, kind, points, question, answer, detail))
    if sum(r[2] for r in ready) != total:
        raise ValueError("各题分值之和与总分不符，请核对。")
    return title, f"{year} 年   ·   {_SUBJECT[subject]}", _fmt(total), ready


@lru_cache(maxsize=1)
def _fonts():
    """只从固定系统目录加载，绝不根据题面查找文件或联网取字。"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont, TTFError

    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    linux = Path("/usr/share/fonts/truetype")
    mac = Path("/System/Library/Fonts")
    regular = (
        (win / "msyh.ttc", 0), (win / "Deng.ttf", 0), (win / "simsun.ttc", 0),
        (linux / "wqy/wqy-zenhei.ttc", 0), (mac / "STHeiti Light.ttc", 0),
    )
    bold = ((win / "msyhbd.ttc", 0), (win / "Dengb.ttf", 0), (mac / "STHeiti Medium.ttc", 0))
    symbols = (
        (win / "cambria.ttc", 1), (win / "seguisym.ttf", 0),
        (linux / "dejavu/DejaVuMathTeXGyre.ttf", 0), (linux / "dejavu/DejaVuSans.ttf", 0),
    )

    def load(group, choices):
        for index, (path, face) in enumerate(choices):
            if not path.is_file():
                continue
            try:
                font = TTFont(f"StudyPilot{group}{index}", str(path), subfontIndex=face)
                pdfmetrics.registerFont(font)
            except (OSError, TTFError):
                continue
            yield font

    body = next(load("Body", regular), None)
    if body is None:
        raise RuntimeError("缺少中文打印字体，请安装微软雅黑、等线或文泉驿正黑后重试。")
    heading = next(load("Heading", bold), body)
    return (body, heading, *load("Math", symbols))


class _Text:
    """以实际嵌入字体测宽和绘制，同一行允许数学符号切换字体。"""

    def __init__(self):
        normal, strong, *other = _fonts()
        self.fonts = ((normal, *other), (strong, normal, *other))
        self.cache = {}

    def glyph(self, c, bold=False):
        key = c, bold
        if key not in self.cache:
            # 当前 PDF 引擎的 ToUnicode 映射只保证基本多文种平面可逆。
            for font in self.fonts[bold]:
                if ord(c) <= 0xFFFF and font.face.charToGlyph.get(ord(c), 0):
                    self.cache[key] = font.fontName, font.stringWidth(c, 1)
                    break
            else:
                raise ValueError(f"打印字体无法呈现字符 U+{ord(c):04X}，请改用等价写法。")
        return self.cache[key]

    def wrap(self, text, size, width, bold=False):
        # 让标点跟随前文，尽量不把数字、单位、英文单词拦腰截断。
        for line in text.split("\n"):
            if not line:
                yield ""
            # 在整段内屏蔽候选断点，整段超出行宽时再按实际字宽回退。
            keep = bytearray(len(line) + 1)
            for match in _KEEP_TOGETHER.finditer(line):
                a, b = match.span()
                keep[a+1:b] = b"\x01" * (b-a-1)
            start = 0
            while start < len(line):
                pos, best, used = start, start, 0
                while pos < len(line):
                    char = line[pos]
                    used += self.glyph(char, bold)[1] * size
                    if used > width + 1e-6:  # 消除逐字累计字宽的浮点舍入误差。
                        break
                    pos += 1
                    if pos == len(line):
                        best = pos
                        break
                    if keep[pos]:
                        continue
                    after = line[pos]
                    if char in "《（【“〔([{「" or after in "，。！？：；、）》】”」〕,.!?;:)]}":
                        continue
                    if char.isascii() and char.isalnum() and after.isascii() and after.isalnum():
                        continue
                    best = pos
                # 单个字形已超过可用宽度时也要前进，避免反复输出空行。
                stop = best if best > start else max(start + 1, pos)
                yield line[start:stop].rstrip()
                start = stop
                while start < len(line) and line[start] == " ":
                    start += 1

    def draw(self, canvas, x, y, text, size, color=_INK, *, bold=False, right=False):
        if right:
            x -= sum(self.glyph(c, bold)[1] for c in text) * size
        pen = canvas.beginText(x, _HEIGHT - y)
        pen.setFillColor(color)
        for face, chars in groupby(text, lambda c: self.glyph(c, bold)[0]):
            pen.setFont(face, size)
            pen.textOut("".join(chars))
        canvas.drawText(pen)


@dataclass(frozen=True)
class _Row:
    role: str
    value: str
    height: float
    label: str = ""


def _content(fonts, kind, points, question, answer, detail):
    for line in fonts.wrap(question, 11.2, _INNER):
        yield _Row("stem", line, 18.8)
    if diagram(question):
        yield _Row("figure", question, 145)
    score = _fmt(points)
    short = any(word in kind for word in ("选择", "判断", "填空", "单选", "多选"))
    if not answer:
        lines = 1 if short else min(9, max(4, int(points) // 2 + 2))
        yield _Row("write", "", 26 * lines, "作答")
        return
    if short:
        tip = f"本题 {score} 分。逐项核对作答，注意选项或结果是否完整。"
    else:
        tip = f"本题 {score} 分。核对关键步骤、计算过程和结论，等价解法酌情给分。"
    for role, label, text, size in (
        ("key", "参考答案", answer, 11), ("step", "解题步骤", detail, 10.6),
        ("score", "评分参考", tip, 9.6),
    ):
        for i, line in enumerate(fonts.wrap(text, size, _INNER - 64)):
            yield _Row(role, line, 18 + (7 if not i else 0), "" if i else label)


def _paginate(fonts, ready, start):
    """短题整题换页。长题在行间分页，续页重印题号，末行与作答区同页。"""
    pages = [[]]
    top = start
    for number, kind, points, question, answer, detail in ready:
        heading = f"第 {number} 题    {kind}"
        title = list(fonts.wrap(heading, 11.4, _INNER - 93, True))
        rows = list(_content(fonts, kind, points, question, answer, detail))
        height = sum(r.height for r in rows)
        first = 0
        while first < len(rows):
            label = title if first == 0 else [f"第 {number} 题    （续）"]
            head = 25 + (len(label) - 1) * 17
            room = _END - top - head
            if height > room and (height + head <= _END - _TOP or room < 90):
                if len(pages) >= 200:
                    raise ValueError("试卷超过 200 页，请分卷导出。")
                pages.append([])
                top = _TOP
                continue
            end, used = first, 0
            while end < len(rows) and used + rows[end].height <= room + 0.01:
                used += rows[end].height
                end += 1
            if end < len(rows) and end - first > 1:
                if rows[end].role in ("write", "score") or end + 1 == len(rows):
                    end -= 1
                    used -= rows[end].height
            pages[-1].append((top, label, _fmt(points), head, rows[first:end]))
            top += head + used + 20
            height -= used
            first = end
    return pages


def _render(paper, solutions):
    from reportlab.pdfgen.canvas import Canvas

    title, subject, total, ready = _review(paper, solutions)
    fonts = _Text()
    titles = list(fonts.wrap(title, 20, _INNER, True))
    start = _TOP + len(titles) * 28 + 50
    pages = _paginate(fonts, ready, start)
    out = BytesIO()
    canvas = Canvas(out, pagesize=(_WIDTH, _HEIGHT), pageCompression=1)
    accent = _TEAL if solutions else _BLUE
    edition = "答案与解析" if solutions else "试卷"
    canvas.setTitle(title + " · " + edition)
    canvas.setAuthor("StudyPilot")

    def draw(x, y, text, size, color=_INK, **kw):
        fonts.draw(canvas, _LEFT + x, y, text, size, color, **kw)

    def line(x1, x2, y, color=_RULE, thickness=0.55):
        canvas.setStrokeColor(color)
        canvas.setLineWidth(thickness)
        canvas.line(_LEFT + x1, _HEIGHT - y, _LEFT + x2, _HEIGHT - y)

    for index, page in enumerate(pages, 1):
        draw(0, 41, subject, 10, accent, bold=True)
        draw(_INNER, 41, edition, 10, accent, bold=True, right=True)
        line(0, _INNER, 53, accent, 1.2)
        if index == 1:
            for i, label in enumerate(titles):
                draw(0, _TOP + i * 28 + 17, label, 20, bold=True)
            y = start - 29
            draw(0, y, f"共 {len(ready)} 题     满分 {total} 分", 10, _MUTED)
            if solutions:
                draw(_INNER, y, "对照原题核算得分", 10, _MUTED, right=True)
            else:
                for x, name, width in ((155, "姓名", 80), (277, "日期", 78), (396, "得分", 63)):
                    draw(x, y, name, 10, _MUTED)
                    line(x + 27, x + 27 + width, y + 2, _MUTED)
        for top, labels, score, head, rows in page:
            canvas.setFillColor(accent)
            canvas.rect(_LEFT, _HEIGHT - top - 14, 3, 13, stroke=0, fill=1)
            for i, label in enumerate(labels):
                draw(10, top + 12 + i * 17, label, 11.4, accent, bold=True)
            draw(_INNER, top + 12, score + " 分", 10.5, accent, bold=True, right=True)
            y = top + head
            for row in rows:
                if row.role == "figure":
                    def label(px, py, text):
                        fonts.draw(canvas, px, _HEIGHT - py, text, 10, accent, bold=True)
                    draw_diagram(canvas, diagram(row.value), _LEFT, _HEIGHT-y-145, _INNER, label)
                elif row.role == "write":
                    draw(0, y + 21, row.label, 9.6, _MUTED)
                    for offset in range(0, int(row.height), 26):
                        line(32, _INNER, y + offset + 23)
                elif row.role == "stem":
                    draw(0, y + 11.5, row.value, 11.2)
                else:
                    baseline = y + row.height - 5
                    if row.label:
                        draw(0, baseline, row.label, 9.6, accent, bold=True)
                    size = {"step": 10.6, "key": 11, "score": 9.6}[row.role]
                    draw(64, baseline, row.value, size, _MUTED if row.role == "score" else _INK)
                y += row.height

        line(0, _INNER, _HEIGHT - 47)
        draw(0, _HEIGHT - 30, edition, 9, _MUTED)
        draw(_INNER, _HEIGHT - 30, f"第 {index} 页  /  共 {len(pages)} 页", 9, _MUTED, right=True)
        canvas.showPage()
    canvas.save()
    return out.getvalue()


def render_paper(paper: dict, *, solutions: bool = False) -> bytes:
    """按需加载打印引擎，串行使用全局注册的可嵌入字体，避免并发串卷。"""
    if not isinstance(solutions, bool):
        raise ValueError("请选择试卷或独立解析。")
    with _WORK:
        try:
            return _render(paper, solutions)
        except ImportError as exc:
            raise RuntimeError("未安装本地 PDF 打印组件 reportlab。") from exc
