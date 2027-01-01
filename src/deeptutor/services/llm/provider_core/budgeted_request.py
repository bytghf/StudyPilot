"""在兼容 OpenAI 的 SDK 每次发送前预留预算，按该次请求的用量回执结算。"""

from __future__ import annotations

from typing import Any

from deeptutor.services.budget import BudgetError, classify_provider, reserve
from deeptutor.services.llm.connection_probe import active_probe
from deeptutor.services.llm.usage_estimation import request_allowance


def _reserve(provider: str, request: dict[str, Any]):
    # 兼容 SDK 在最终请求体上合并额外参数的行为。请求头和凭据不参与计量。
    body = {
        key: value for key, value in request.items()
        if key not in {"extra_headers", "extra_query", "extra_body", "timeout"}
    }
    body.update(request.get("extra_body") or {})
    # 服务商托管检索可能在同一次请求中另行计费，普通函数工具不受影响。
    if provider != "local" and any(
        isinstance(tool, dict) and tool.get("type") in {"web_search", "web_search_preview", "web_fetch"}
        for tool in body.get("tools") or ()
    ):
        raise BudgetError("服务商托管搜索或抓取尚未单独计价，请先关闭此工具。")
    cap = body.get("max_completion_tokens") or body.get("max_output_tokens") or body.get("max_tokens")
    n = body.get("n", 1)
    if type(cap) is not int or cap <= 0 or type(n) is not int or n <= 0:
        raise BudgetError("缺少有效的输出限制，无法预估本次费用。")
    allowance, images = request_allowance(body)
    return reserve(
        provider=provider, model=body["model"],
        feature="图片识别" if images else "文本对话",
        input_tokens=allowance, max_tokens=cap * n,
    )


def _field(obj: Any, name: str) -> Any:
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _usage(response: Any) -> Any:
    # 原始回执只传给费用账本。提前归一化会丢失非法值、缺失字段和相互矛盾的分项。
    nested = _field(response, "response")
    return _field(nested if nested is not None else response, "usage")


class _BudgetStream:
    """消费终帧后只结算一次，回调中断也由 managed_openai_stream 关闭。"""

    def __init__(self, stream, ticket):
        self.stream = stream
        self.ticket = ticket
        self.usage = None
        self.finished = False

    def _finish(self, success: bool):
        if not self.finished:
            self.finished = True
            if success:
                self.ticket.settle(self.usage)
            else:
                self.ticket.fail()

    async def __aiter__(self):
        seen_frame = False
        chat_finished = False
        try:
            async for frame in self.stream:
                kind = _field(frame, "type")
                choices = _field(frame, "choices")
                usage = _usage(frame)
                if kind in ("response.completed", "response.incomplete"):
                    # Responses 终态直接携带最终账单，不继承推理过程中的用量。
                    self.usage = usage
                    self._finish(True)
                elif kind in ("error", "response.failed"):
                    self._finish(False)
                elif choices:
                    # 部分兼容服务把用量附在结束原因所在的分片。此后若仍有
                    # 正文或工具分片，先前的计数就不能代表整次调用。
                    chat_finished = all(_field(choice, "finish_reason") for choice in choices)
                    self.usage = usage if chat_finished else None
                elif usage is not None or kind or _field(frame, "delta") is not None:
                    # OpenAI 兼容接口的独立用量尾帧跟在其他分片之后，choices 为空。
                    # 某些网关在明确结束后省略 choices。首帧或非终态用量不得单独结算。
                    trailer = (
                        seen_frame and (choices == [] or (chat_finished and choices is None))
                        and kind in (None, "chat.completion.chunk", "usage")
                        and _field(frame, "delta") is None
                    )
                    self.usage = usage if trailer else None
                seen_frame = True
                yield frame
            self._finish(True)
        finally:
            self._finish(False)

    async def close(self):
        try:
            self._finish(False)
        finally:
            close = getattr(self.stream, "close", None) or getattr(self.stream, "aclose", None)
            if close:
                await close()


async def budgeted_create(create, request: dict[str, Any], endpoint: str) -> Any:
    from deeptutor.services.material_access import MaterialDenied, check_model_request

    check_model_request(endpoint, request)
    provider = classify_provider(endpoint)
    request = dict(request)
    # 未明确指定输出上限的原生请求使用与服务层一致的 4096，并真正下发该限制。
    if all(request.get(k) is None for k in ("max_tokens", "max_completion_tokens", "max_output_tokens")):
        request["max_tokens"] = 4096
    if request.get("stream") and "messages" in request and provider == "deepseek":
        request["stream_options"] = {**(request.get("stream_options") or {}), "include_usage": True}
    probe = active_probe.get()
    if probe is not None:
        probe.claim()
    ticket = _reserve(provider, request)
    try:
        # A concurrent settings change during reservation must still win.
        check_model_request(endpoint, request)
    except MaterialDenied:
        ticket.fail(charged=False)
        raise
    try:
        response = await create(**request)
    except BaseException as exc:
        status = getattr(exc, "status_code", None) or getattr(
            getattr(exc, "response", None), "status_code", None
        )
        # 明确拒绝的请求未执行推理。超时、中断和服务端故障的账单状态未知。
        if status in {400, 401, 402, 403, 404, 422, 429}:
            ticket.fail(charged=False)
        else:
            ticket.fail()
        raise
    if request.get("stream"):
        return _BudgetStream(response, ticket)
    ticket.settle(_usage(response))
    return response
