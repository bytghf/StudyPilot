"""本地幂函数积分图。只接受有界的十进制数和整数幂，绝不执行 PDF 表达式。"""
from __future__ import annotations

import base64
from decimal import Decimal
from fractions import Fraction
from io import BytesIO
import re
from threading import Lock

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deeptutor.core.turn_request import PdfTextSelection
from deeptutor.services.rag.reader_selection import source_text

_NUMBER = r"[+-]?(?:[0-9]{1,3}(?:\.[0-9]{0,4})?|\.[0-9]{1,4})"
# 先区分 Unicode 上、下标，再转换数字。整行做 NFKC 会把 ∫₀² 和 ∫₀₂ 混成同一个式子。
_SCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-0123456789+-")
_TERM = r"\s*x(?:\s*\^\s*(?P<ascii>[1-6]|\{[1-6]\})|\s*(?P<sup>[¹²³⁴⁵⁶]))?\s*d\s*x[。；;]?"
_VALUE = rf"(?:{_NUMBER}|\{{{_NUMBER}\}})"
_ASCII = re.compile(rf"∫\s*_\s*({_VALUE})\s*\^\s*({_VALUE})" + _TERM)
_UNICODE = re.compile(r"∫\s*([₊₋]?[₀-₉]{1,3})\s*([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,3})" + _TERM)
_LABELED = re.compile(
    rf"下限\s*(?:a\s*=\s*)?({_NUMBER})\s*[,，、;；]\s*上限\s*(?:b\s*=\s*)?({_NUMBER})"
    r"(?:\s*[,，、;；。:：]\s*|\s+)∫" + _TERM
)
_RENDER_LOCK = Lock()


class PowerBounds(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    lower: str = Field(max_length=10, pattern=f"^{_NUMBER}$")
    upper: str = Field(max_length=10, pattern=f"^{_NUMBER}$")
    power: int = Field(ge=1, le=6)

    @model_validator(mode="after")
    def bounds(self):
        if not -100 <= Decimal(self.lower) < Decimal(self.upper) <= 100:
            raise ValueError("积分上下限应在 -100 至 100 内，且下限小于上限。")
        return self

    def canonical(self):
        def fmt(value):
            return format(Decimal(value).normalize(), "f") if Decimal(value) else "0"

        return {"lower": fmt(self.lower), "upper": fmt(self.upper), "power": self.power}


class UncertainPowerError(ValueError):
    """版式提示幂次可能落在文字层之外，不能用默认一次幂。"""


def extract_bounds(
    lines: list[str], selection: PdfTextSelection | None = None, *,
    review_lines: frozenset[int] = frozenset(),
) -> PowerBounds:
    """仅在唯一积分式中读取明确标记的上下限，不从相邻题目拼出参数。"""
    # 选区沿用原页的 Unicode 码点与换行。只允许完整行，避免截掉系数或后续加项。
    original = lines
    offset = 0
    if selection is not None:
        text = "\n".join(lines)
        start, end = selection.start, selection.end
        if end > len(text) or not text[start:end].strip():
            raise ValueError("请在当前页选择一个完整的积分式。")
        fragment = text[start:end]
        start += len(fragment) - len(fragment.lstrip())
        end -= len(fragment) - len(fragment.rstrip())
        if text[text.rfind("\n", 0, start) + 1:start].strip() or text[end:].partition("\n")[0].strip():
            raise ValueError("请选中完整的公式行。")
        offset = text.count("\n", 0, start)
        lines = text[start:end].split("\n")
    lines = [s.replace("−", "-").strip() for s in lines if s.strip()]
    page = "\n".join(lines)
    if page.count("∫") != 1 or re.search(r"[∬∭∮∯∰]|\\(?:i+nt|oint)\b", page):
        raise ValueError("未找到唯一可核对的幂函数积分，请手动填写参数。")

    index = next(i for i, text in enumerate(lines) if "∫" in text)
    line = lines[index]
    if "下限" in page or "上限" in page:
        if "下限" not in line and index:
            line = lines[index - 1] + " " + line
        match = _LABELED.fullmatch(line) if page.count("下限") == page.count("上限") == 1 else None
    else:
        match = _UNICODE.fullmatch(line) or _ASCII.fullmatch(line)
    if not match:
        raise ValueError("积分式或上下限不明确，请手动填写参数。")
    # PDF 的上标有时独立成行，不能把该页直接判定为一次幂。
    if not match["ascii"] and not match["sup"]:
        # 选区边界之外仍有可能是 PDF 单独提取的上标，按原页检查。
        position = next(i for i in range(offset, len(original)) if "∫" in original[i])
        if position in review_lines:
            raise UncertainPowerError("公式附近可能有分离的上下标，请对照原图手动填写幂次。")
        adjacent = [
            next((s.strip().replace("−", "-") for s in side if s.strip()), "")
            for side in (reversed(original[:position]), original[position + 1:])
        ]
        if any(re.fullmatch(r"[⁺⁻+-]?[0-9⁰¹²³⁴⁵⁶⁷⁸⁹]+", text) for text in adjacent):
            raise UncertainPowerError("积分式附近有单独的数字，请对照原图手动输入幂次。")
    lower, upper = (match[k].strip("{}").translate(_SCRIPTS) for k in (1, 2))
    exponent = match["ascii"] or match["sup"] or "1"
    return PowerBounds(lower=lower, upper=upper, power=int(exponent.strip("{}").translate(_SCRIPTS)))


def evaluate(bounds: PowerBounds) -> tuple[Fraction, Fraction]:
    a, b = Fraction(bounds.lower), Fraction(bounds.upper)
    k = bounds.power + 1
    integral = (b**k - a**k) / k
    # 奇次幂跨过零点时把两块面积分别取正，避免定积分抵消。
    area = (a**k + b**k) / k if k % 2 == 0 and a < 0 < b else abs(integral)
    return integral, area


def _plot(bounds: PowerBounds) -> str:
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    import numpy as np

    a, b, n = float(bounds.lower), float(bounds.upper), bounds.power
    with mpl.rc_context({"text.usetex": False, "font.family": "DejaVu Sans"}):
        fig = Figure(figsize=(6.4, 3.8), dpi=150, layout="constrained")
        canvas = FigureCanvasAgg(fig)
        ax = fig.subplots()
        x = np.linspace(a, b, 501)
        if a < 0 < b:
            x = np.sort(np.append(x, 0.0))
        y = x**n
        ax.set_axisbelow(True)
        ax.grid(True, color="#e4eaf0", lw=0.7)
        ax.spines[:].set_visible(False)
        ax.fill_between(x, 0, y, where=y >= 0, color="#9ce2d1", alpha=.84)
        ax.fill_between(x, 0, y, where=y <= 0, color="#ffbc91", alpha=.84)
        ax.plot(x, y, color="#104969", linewidth=2.1)
        ax.vlines([a, b], [0, 0], [a**n, b**n], color="#446177", linestyles="--")
        ax.axhline(0, color="#33465c", lw=1)
        if a <= 0 <= b:
            ax.axvline(0, color="#33465c", lw=1)
        ax.scatter([a, b], [a**n, b**n], s=23, c="#104969", zorder=3)
        ax.set_xlim(a - .09 * (b - a), b + .09 * (b - a))
        ax.margins(y=.12)
        ax.set_xticks([a, b] if b-a < .002 else np.linspace(a, b, 5))
        ax.ticklabel_format(axis="x", useOffset=False, style="plain")
        ax.tick_params(length=0, labelsize=9, colors="#354c62")
        ax.set_xlabel("x", loc="right")
        params = bounds.canonical()
        formula = "x" if n == 1 else f"x^{n}"
        ax.set_title(f"$y={formula}$      [{params['lower']}, {params['upper']}]",
                     loc="left", color="#104969", fontsize=13, pad=12)
        buffer = BytesIO()
        canvas.print_png(buffer)
        fig.clear()
        return base64.b64encode(buffer.getvalue()).decode("ascii")


def render_integral(root, path, digest, page, parameters, selection: PdfTextSelection | None = None):
    # 手填时也核对原件与物理页，不能把旧图挂到同名的新版资料。
    from deeptutor.services.rag.pdf_quality import _open

    if selection is not None and (selection.page != page or parameters is not None):
        raise ValueError("选区必须来自本页，且不能与手动参数一起使用。")
    with _open(root, path, digest) as (pdf, _, _, _):
        if not 1 <= page <= len(pdf):
            raise ValueError("超出原件页码。")
        if parameters is None:
            layer = source_text(root, path, digest, page)
            lines = layer["lines"]
            bounds = extract_bounds(
                [line["text"] for line in lines], selection,
                review_lines=frozenset(i for i, line in enumerate(lines) if "review_rect" in line),
            )
        else:
            bounds = parameters
        integral, area = evaluate(bounds)
        with _RENDER_LOCK:
            png = _plot(bounds)
        return {
            "source_hash": digest, "page": page,
            "origin": "selection" if selection else "manual" if parameters else "pdf",
            **({"selection": selection.model_dump()} if selection else {}),
            "parameters": bounds.canonical(), "integral": str(integral), "area": str(area),
            "png_base64": png,
        }
