"""在调用方已获准使用的知识库内，从同一版 PDF 还原阅读选区。"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
import math
from pathlib import Path
import re

from deeptutor.services.rag.source_visuals import page_image, source_file
from deeptutor.services.rag.visual_assets import _sha256_file

MAX_LINES = 3000
MAX_PAGE_CHARS = 100_000
MAX_SELECTION_CHARS = 3000


def _validate(source_path: str, source_hash: str, page: int) -> None:
    if (
        not isinstance(source_path, str)
        or not source_path.lower().endswith(".pdf")
        or re.search(r"[\x00-\x1f\\:]", source_path)
        or any(part in {"", ".", ".."} for part in source_path.split("/"))
        or not isinstance(source_hash, str)
        or not re.fullmatch("[0-9a-f]{64}", source_hash)
        or type(page) is not int
        or page < 1
    ):
        raise ValueError("请提供有效的 PDF、资料版本和页码。")


def _review_lines(sheet, textpage, flags, rows, lines):
    """普通页仅用已有文字层。有字号差异和数字时，按原位置核实字形。"""
    largest = max((s["size"] for line in lines for s in line["spans"]), default=0)
    if not any(s["size"] <= 0.82 * largest and re.search(r"[0-9]", s["text"])
               for line in lines for s in line["spans"]):
        return

    # 普通 dict 有时把 x 与 dx 合并成同一文本块。这里复用文字页，只读字形几何，
    # 绝不以第二份文本改写用户可选择的内容、顺序或字符偏移。
    blocks = sheet.get_text("rawdict", flags=flags, textpage=textpage, sort=True)["blocks"]
    raw = (line for block in blocks for line in block.get("lines", ()))
    i = 0
    for line in raw:
        if i >= len(lines):
            return
        if line["bbox"] != lines[i]["bbox"]:
            continue
        chars = [char["c"] for span in line["spans"] for char in span["chars"]]
        if "".join(chars) != rows[i]["text"]:
            continue
        # 字体矩阵可能有百万分之几的舍入误差，仅容忍近似水平的方向。
        dx, dy = line["dir"]
        if abs(dx - 1) <= 1e-5 and abs(dy) <= 1e-5 and line["wmode"] == 0:
            yield i, line
        i += 1


def _add_review_rects(sheet, textpage, flags, rows: list[dict], lines: list[dict]) -> None:
    """确认有数字上下标时标记整行。只有每处都能安全定位时才提供建议框。"""
    import pymupdf

    bases, digits = [], []
    for i, line in _review_lines(sheet, textpage, flags, rows, lines):
        for span in line["spans"]:
            size = span["size"]
            if not 2 <= size <= 96:
                continue
            chars = span["chars"]
            text = "".join(c["c"] for c in chars)
            if len(text) != len(chars):
                continue
            for m in re.finditer(r"[A-Za-zα-ωΑ-Ω)\]]|[+−-]?[0-9]{1,4}", text):
                char = chars[m.start()]
                x, y = char["origin"]
                if not all(map(math.isfinite, (x, y, *char["bbox"]))):
                    continue
                if m[0][-1].isdigit():
                    box = pymupdf.Rect(char["bbox"]) | pymupdf.Rect(chars[m.end() - 1]["bbox"])
                    digits.append((x, y, size, i, box, m[0]))
                else:
                    bases.append((char["bbox"][2], y, size, i))
                if len(bases) + len(digits) > 8192:
                    return
    if not digits or not bases:
        return

    # 横向窄窗找近邻，重叠的密集文本不做猜测。过滤基线相同的普通数字。
    digits.sort(key=lambda item: item[0])
    xs = [item[0] for item in digits]
    pairs = []
    uses = Counter()
    ambiguous = set()
    for right, baseline, em, index in bases:
        lo = bisect_left(xs, right - 0.06 * em)
        hi = bisect_right(xs, right + 0.22 * em)
        if hi - lo > 64:
            ambiguous.add(index)
            continue
        matches = []
        for k in range(lo, hi):
            shift = (digits[k][1] - baseline) / em
            if 0.45 <= digits[k][2] / em <= 0.82 and (
                -0.8 <= shift <= -0.2 or 0.12 <= shift <= 0.48
            ):
                matches.append(k)
                uses[k] += 1
        if matches:
            # 明确识别出风险后先要求手动核对。不能因某一处有框就漏掉同一行的另一处。
            rows[index]["review_rect"] = None
            if len(matches) == 1:
                pairs.append((index, matches[0], em))
            else:
                ambiguous.add(index)

    # 基底行加上匹配的小数字即可。数字若与其他正文共行，不扩大到无关内容。
    for k in uses:
        _, _, _, j, _, digit_text = digits[k]
        if rows[j]["text"] == digit_text:
            rows[j]["review_rect"] = None
    boxes = {}
    reverse = {}
    for index, k, em in pairs:
        if uses[k] != 1:
            ambiguous.add(index)
            continue
        _, _, _, j, digit_box, digit_text = digits[k]
        box, size = boxes.get(index, (pymupdf.Rect(lines[index]["bbox"]), 0))
        boxes[index] = (box | digit_box, max(size, em))
        if index != j and rows[j]["text"] == digit_text:
            reverse[j] = index

    area = sheet.rect
    for i, (box, em) in boxes.items():
        if i in ambiguous or box.height > 0.15 * sheet.cropbox.height or box.height > 2.8 * em:
            continue
        pad = 0.12 * em
        visible = ((box + (-pad, -pad, pad, pad)) * sheet.rotation_matrix) & area
        if (visible.is_empty or not all(map(math.isfinite, visible))
                or visible.width * visible.height > 0.15 * area.width * area.height):
            continue
        rows[i]["review_rect"] = [
            (visible.x0 - area.x0) / area.width, (visible.y0 - area.y0) / area.height,
            (visible.x1 - area.x0) / area.width, (visible.y1 - area.y0) / area.height,
        ]
    for j, i in reverse.items():
        rows[j]["review_rect"] = rows[i]["review_rect"]


def _page_lines(sheet) -> list[dict]:
    import pymupdf

    # 文本边界是未旋转页坐标，图片按已旋转的可见页渲染。
    area = sheet.rect
    if area.is_empty or area.is_infinite:
        raise ValueError("原页尺寸无效。")
    rotation = sheet.rotation_matrix
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    textpage = sheet.get_textpage(flags=flags)
    blocks = sheet.get_text("dict", flags=flags, textpage=textpage, sort=True)["blocks"]
    lines = []
    source_lines = []
    size = 0
    for block in blocks:
        for line in block.get("lines", ()):
            text = "".join(span["text"] for span in line["spans"])
            if not text.strip():
                continue
            box = (pymupdf.Rect(line["bbox"]) * rotation) & area
            if box.is_empty or not all(math.isfinite(v) for v in box):
                continue
            size += len(text) + bool(lines)
            if len(lines) >= MAX_LINES or size > MAX_PAGE_CHARS:
                # 截断会让网页和服务端对同一段文字的偏移产生歧义。
                raise ValueError("本页文字过多，请改用框选。")
            source_lines.append(line)
            lines.append({
                "text": text,
                "rect": [
                    (box.x0 - area.x0) / area.width, (box.y0 - area.y0) / area.height,
                    (box.x1 - area.x0) / area.width, (box.y1 - area.y0) / area.height,
                ],
            })
    if size <= 20_000:
        _add_review_rects(sheet, textpage, flags, lines, source_lines)
    return lines


def source_text(kb_dir: Path, source_path: str, source_hash: str, page: int) -> dict:
    """提供单页文字层。扫描页没有文字时仍可用原页图片框选。"""
    _validate(source_path, source_hash, page)
    import pymupdf

    try:
        source = source_file(kb_dir, source_path)
        if source.stat().st_size > 512 * 1024 * 1024:
            raise ValueError("PDF 超出原页读取大小限制。")
        if _sha256_file(source) != source_hash:
            raise ValueError("资料已更换，请重新选择 PDF。")
        with pymupdf.open(source) as document:
            if document.needs_pass or not document.is_pdf:
                raise ValueError("请使用可读取的未加密 PDF。")
            count = len(document)
            if page > count:
                raise ValueError("所选页超出 PDF 范围。")
            lines = _page_lines(document[page - 1])
        if _sha256_file(source) != source_hash:
            raise ValueError("读取时资料已更换，请重新选择 PDF。")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("无法核实 PDF 文字层，请检查原件。") from exc
    return {"source_hash": source_hash, "page": page, "page_count": count, "lines": lines}


def build_selection(
    kb_dir: Path, source_path: str, source_hash: str, selection: dict
) -> tuple[str, bytes | None, str | None]:
    """只按经过核验的位置重建所选内容，不接收客户端提供的正文、图片或路径。"""
    if not isinstance(selection, dict):
        raise ValueError("请重新选择原文或图表。")
    page = selection.get("page")
    _validate(source_path, source_hash, page)
    if selection.get("kind") == "text" and set(selection) == {"kind", "page", "start", "end"}:
        start, end = selection["start"], selection["end"]
        if (type(start) is not int or type(end) is not int or start < 0
                or not 0 < end - start <= MAX_SELECTION_CHARS):
            raise ValueError("请在单页内划选 1 至 3000 个字符。")
        lines = source_text(kb_dir, source_path, source_hash, page)["lines"]
        # 与网页按换行连接后的 Unicode 码点偏移相同，保留首尾原始空格。
        text = "\n".join(line["text"] for line in lines)
        if end > len(text) or not text[start:end].strip():
            raise ValueError("选区为空或超出原文，请重新划选。")
        return text[start:end], None, None
    if selection.get("kind") == "region" and set(selection) == {"kind", "page", "rect"}:
        rect = selection["rect"]
        if (not isinstance(rect, list) or len(rect) != 4
                or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in rect)
                or rect[0] >= rect[2] or rect[1] >= rect[3]):
            raise ValueError("框选范围无效，请在原页内重新框选。")
        try:
            record, image = page_image(
                kb_dir, source_path, page, expected_hash=source_hash, region=rect
            )
        except OSError as exc:
            raise ValueError("无法核实框选图片，请重新选择 PDF。") from exc
        return "", image, record["mime_type"]
    raise ValueError("选区类型或字段不正确，请重新选择。")
