"""StudyPilot 模型费用账本。按北京时间计月，部署内共享一个额度。

原有 usage_ledger 按用户记录逻辑调用，保留其统计口径。这里按实际发送的
请求预留和结算，重试单独入账，不把原账本重复累加。只存计量信息。
"""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from ipaddress import ip_address
from pathlib import Path
import re
import sqlite3
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.utils.secret_files import ensure_private_directory, ensure_private_file

CHINA = timezone(timedelta(hours=8))
UNIT = 1_000_000_000  # 内部使用十亿分之一元，单次微小费用也保留
MAX_TOKENS = 1_000_000_000
PAGE_SIZE = 30
FEATURES = {
    "chat": "文本对话", "deep_solve": "深度解题", "deep_question": "智能出题",
    "deep_research": "深度研究", "ask_questions": "引导提问", "visualize": "可视化",
    "mastery_path": "学习路径", "immersive_reading": "沉浸阅读",
    "math_animator": "数学动画", "video_lesson": "视频课程", "audio_overview": "音频概览",
}


class BudgetError(RuntimeError):
    retryable = False


def classify_provider(url: str) -> str:
    """仅在官方端点使用对应报价，模型名本身不能证明服务商。"""
    try:
        parts = urlsplit(str(url))
        host = parts.hostname or ""
        if parts.scheme not in ("http", "https") or parts.username is not None:
            return "other"
        if parts.scheme == "https" and parts.port in (443, None):
            if host == "api.deepseek.com":
                return "deepseek"
        if host == "localhost" or ip_address(host).is_loopback:
            return "local"
    except ValueError:
        pass
    return "other"


def _cost(provider: str, model: str, stamp: datetime, inputs: int, outputs: int,
          cached: int = 0, *, reserve_peak: bool = False) -> int:
    """2026-12-27 核对官方价格，返回整数金额。未知价格禁止发送。"""
    # https://api-docs.deepseek.com/zh-cn/quick_start/pricing/
    if provider == "local":
        return 0
    if provider == "deepseek" and model == "deepseek-flash":
        # 暂不判断法定假日，工作日高峰按较高价估算。预留不使用缓存折扣。
        peak = stamp.weekday() < 5 and (9 <= stamp.hour < 12 or 14 <= stamp.hour < 18)
        return (cached * 20 + (inputs - cached) * 1000 + outputs * 4000) * (
            2 if reserve_peak or peak else 1
        )
    raise BudgetError("该服务商或模型尚未核定价格，已暂停请求。请先确认价格或切换到已计价模型。")


def _now() -> datetime:
    return datetime.now(CHINA)


def _billable_tokens(usage: Any, *, embedding: bool) -> tuple[int, int, int] | None:
    """严格核对原始回执。通用统计会补零、截断缓存和推算总数，不能代替费用校验。"""
    from pydantic import BaseModel

    from deeptutor.services.llm.usage_frame import usage_mapping

    hit_keys = ("cached_tokens", "cache_read_input_tokens", "prompt_cache_hit_tokens",
                "cached_content_token_count")
    detail_keys = ("prompt_tokens_details", "input_tokens_details")

    def fields(obj, keys):
        if isinstance(obj, BaseModel):
            # SDK 未提供的可选字段会默认填 None，保留其与显式非法值的区别。
            return obj.model_dump(exclude_unset=True, warnings=False)
        return usage_mapping(obj, keys=keys)

    def count(sources, *names: str) -> int | None:
        result = None
        for source in sources:
            for name in names:
                if name not in source:
                    continue
                value = source[name]
                if type(value) is not int or not 0 <= value <= 2 * MAX_TOKENS:
                    raise ValueError
                if result is not None and result != value:
                    raise ValueError  # 同一计数的多个别名必须一致
                result = value
        return result

    try:
        frame = fields(usage, (
            "prompt_tokens", "input_tokens", "completion_tokens", "output_tokens", "total_tokens",
            "prompt_cache_miss_tokens", "cache_creation_input_tokens", *hit_keys, *detail_keys,
        ))
        base = [frame]
        incoming = count(base, "prompt_tokens", "input_tokens")
        outgoing = count(base, "completion_tokens", "output_tokens")
        total = count(base, "total_tokens")
        if embedding:
            # 向量接口可只返回总数，且没有生成词元。
            if outgoing not in (0, None):
                return None
            incoming = total if incoming is None else incoming
            outgoing = 0
        if incoming is None or outgoing is None:
            return None

        cache_sources = [frame]
        for key in detail_keys:
            detail = frame.get(key)
            if detail is not None:
                if isinstance(detail, (str, bytes, list, tuple, bool, int, float)):
                    return None
                cache_sources.append(fields(detail, ("cached_tokens", "cache_write_tokens")))
        cached = count(cache_sources, *hit_keys) or 0
        writes = count(cache_sources, "cache_creation_input_tokens", "cache_write_tokens") or 0
        misses = count(base, "prompt_cache_miss_tokens")
    except (ValueError, TypeError, OverflowError):
        return None

    # 原生 Anthropic 用量另列缓存读写，OpenAI 兼容接口的输入已包含缓存。
    if "prompt_tokens" not in frame and "input_tokens" in frame and (
        "cache_read_input_tokens" in frame or "cache_creation_input_tokens" in frame
    ):
        incoming += cached + writes
    if not 0 < incoming <= MAX_TOKENS or outgoing > MAX_TOKENS:
        return None
    if total is not None and total != incoming + outgoing:
        return None
    if cached + writes > incoming or (misses is not None and cached + misses != incoming):
        return None
    return incoming, outgoing, cached


def _feature(label: str) -> str:
    if label in ("图片识别", "向量化"):
        return label
    from deeptutor.services.llm.metrics import current_usage

    source = getattr(current_usage.get(), "source", "")
    return FEATURES.get(source, "文本对话")


@dataclass(frozen=True)
class Ticket:
    store: BudgetStore
    request_id: str

    def settle(self, usage: Any) -> None:
        self.store.finish(self.request_id, "success", usage)

    def fail(self, *, charged: bool = True) -> None:
        self.store.finish(self.request_id, "uncertain" if charged else "failed", None)


class BudgetStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _transaction(self):
        try:
            ensure_private_directory(self.path.parent)
            with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
                ensure_private_file(self.path)
                db.row_factory = sqlite3.Row
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS budget_limits (
                    month TEXT PRIMARY KEY, amount INTEGER NOT NULL)""")
                db.execute("""CREATE TABLE IF NOT EXISTS budget_calls (
                    request_id TEXT PRIMARY KEY, month TEXT NOT NULL, started_at TEXT NOT NULL,
                    provider TEXT NOT NULL, model TEXT NOT NULL, feature TEXT NOT NULL,
                    status TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL,
                    cached_tokens INTEGER NOT NULL, spent INTEGER NOT NULL, held INTEGER NOT NULL)""")
                db.execute("""CREATE INDEX IF NOT EXISTS budget_month
                              ON budget_calls(month, started_at DESC)""")
                yield db
        except (sqlite3.Error, OSError, OverflowError) as exc:
            raise BudgetError("费用账本暂不可用，请检查磁盘空间与写入权限后再试。") from exc

    @staticmethod
    def _limit(db, month):
        row = db.execute("SELECT amount FROM budget_limits WHERE month<=? ORDER BY month DESC LIMIT 1",
                         (month,)).fetchone()
        return row[0] if row else 100 * UNIT

    def set_limit(self, amount) -> None:
        try:
            value = Decimal(str(amount))
            if not value.is_finite() or not 100 <= value <= 200 or value != value.quantize(Decimal(".01")):
                raise ValueError
        except (InvalidOperation, ValueError):
            raise ValueError("月度预算需在 100 至 200 元之间，最多保留两位小数。") from None
        with self._transaction() as db:
            db.execute("INSERT OR REPLACE INTO budget_limits VALUES (?, ?)",
                       (_now().strftime("%Y-%m"), int(value * UNIT)))

    def reserve(self, *, provider: str, model: str, feature: str,
                input_tokens: int, max_tokens: int) -> Ticket:
        if any(type(n) is not int or not 0 <= n <= MAX_TOKENS for n in (input_tokens, max_tokens)):
            raise BudgetError("无法估算本次用量，请检查输入和输出上限。")
        if feature == "图片生成":
            if input_tokens or max_tokens:
                raise BudgetError("生图按张计费，请不要传入词元数量。")
        else:
            feature = _feature(feature)
        key = uuid4().hex
        with self._transaction() as db:
            stamp = _now()
            month = stamp.strftime("%Y-%m")
            if feature == "图片生成":
                raise BudgetError("本版不提供图片生成。")
            hold = _cost(provider, model, stamp, input_tokens, max_tokens, reserve_peak=True)
            if hold:
                used = db.execute("SELECT COALESCE(SUM(spent+held),0) FROM budget_calls WHERE month=?",
                                  (month,)).fetchone()[0]
                remaining = self._limit(db, month) - used
                if hold > remaining:
                    raise BudgetError(
                        f"本月预算不足，本次预计需预留 {hold/UNIT:.6f} 元，"
                        f"可用 {max(0, remaining)/UNIT:.6f} 元。已停止发送，请在设置的用量统计中查看。"
                    )
            # 不保存用户自定义的本地路径或可能含凭据的模型字符串。
            if provider == "local" and not re.fullmatch(r"[\w.:-]{1,100}", model):
                model = "本地模型"
            db.execute("INSERT INTO budget_calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (key, month, stamp.isoformat(), provider, model, feature, "reserved",
                        input_tokens, max_tokens, 0, 0, hold))
        return Ticket(self, key)

    def finish(self, key: str, status: str, usage: Any) -> None:
        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM budget_calls WHERE request_id=? AND status IN ('reserved','uncertain')",
                (key,),
            ).fetchone()
            if row is None:
                return
            # 待核金额已经计入原月花费。仅凭该请求的有效词元回执原位更正一次，
            # 不允许迟到的失败通知、缺失用量或按张计费请求释放待核金额。
            late = row["status"] == "uncertain"
            if late and (status != "success" or row["feature"] == "图片生成"):
                return
            # 超时、取消或回执不完整时保守计入预留额，防止无回执造成额度绕过。
            inputs, outputs, cached, spent = row["input_tokens"], row["output_tokens"], 0, row["held"]
            if status == "failed":
                inputs = outputs = spent = 0
            elif status == "success" and row["feature"] != "图片生成":
                counts = _billable_tokens(usage, embedding=row["feature"] == "向量化")
                if counts is not None:
                    inputs, outputs, cached = counts
                    spent = _cost(row["provider"], row["model"], datetime.fromisoformat(row["started_at"]),
                                  inputs, outputs, cached)
                elif late:
                    return
                else:
                    status = "estimated"
            db.execute("""UPDATE budget_calls SET status=?,input_tokens=?,output_tokens=?,
                          cached_tokens=?,spent=?,held=0 WHERE request_id=?""",
                       (status, inputs, outputs, cached, spent, key))


    def remaining_cny(self) -> float:
        """报价只读取当前月余额，最终以发送前事务内重新核算为准。"""
        with self._transaction() as db:
            month = _now().strftime("%Y-%m")
            used = db.execute("SELECT COALESCE(SUM(spent+held),0) FROM budget_calls WHERE month=?",
                              (month,)).fetchone()[0]
            return max(0, self._limit(db, month) - used) / UNIT

    def summary(self, month: str | None = None, page: int = 1) -> dict[str, Any]:
        now = _now()
        current = now.strftime("%Y-%m")
        if month is None:
            month = current
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month) or not 1 <= page <= 10_000_000:
            raise ValueError("请检查月份和页码。")
        with self._transaction() as db:
            # 进程意外退出时不能确定服务商是否扣费，转为待核实，保持占用总额。
            db.execute("""UPDATE budget_calls SET status='uncertain',spent=held,held=0
                          WHERE month=? AND status='reserved' AND started_at<?""",
                       (month, (now - timedelta(days=1)).isoformat()))
            limit = self._limit(db, month)
            calls, spent, held = db.execute(
                """SELECT COUNT(*),COALESCE(SUM(spent),0),COALESCE(SUM(held),0)
                   FROM budget_calls WHERE month=?""", (month,)
            ).fetchone()
            result = {
                "month": month, "current_month": current, "limit_cny": limit / UNIT,
                "spent_cny": spent / UNIT, "reserved_cny": held / UNIT,
                "remaining_cny": max(0, limit - spent - held) / UNIT,
                "warning": (spent + held) * 5 >= limit * 4, "exhausted": spent + held >= limit,
                "total_calls": calls, "page": page,
            }
            for label, expr in (("day", "substr(started_at,1,10)"), ("model", "model"),
                                ("provider", "provider"), ("feature", "feature")):
                # 仅使用上方固定列名，月份及分页参数均绑定。
                rows = db.execute(
                    f"""SELECT {expr} AS name, COUNT(*), SUM(input_tokens), SUM(output_tokens),
                               SUM(spent), SUM(held)
                        FROM budget_calls WHERE month=? GROUP BY 1 ORDER BY 1""", (month,)
                )
                result["by_" + label] = [
                    {"name": name, "calls": n, "input_tokens": a, "output_tokens": b,
                     "spent_cny": cost / UNIT, "reserved_cny": pending / UNIT}
                    for name, n, a, b, cost, pending in rows
                ]
            details = db.execute(
                """SELECT started_at,provider,model,feature,status,input_tokens,output_tokens,
                          cached_tokens,spent,held FROM budget_calls WHERE month=?
                   ORDER BY started_at DESC,rowid DESC LIMIT ? OFFSET ?""",
                (month, PAGE_SIZE, (page - 1) * PAGE_SIZE)
            )
            records = []
            for row in details:
                item = dict(row)
                item["spent_cny"] = item.pop("spent") / UNIT
                item["reserved_cny"] = item.pop("held") / UNIT
                records.append(item)
            result["records"] = records
            return result


def get_store() -> BudgetStore:
    # 共用管理员模型凭据的不同账号不能各自重复消费同一笔预算。
    return BudgetStore(get_runtime_data_root() / "system" / "budget.sqlite3")


def reserve(**kwargs) -> Ticket:
    return get_store().reserve(**kwargs)
