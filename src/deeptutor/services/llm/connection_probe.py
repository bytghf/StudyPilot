"""仅用于单次、非流式连接验证。保留时序和类别，不保存请求和响应内容。"""

from __future__ import annotations

from contextvars import ContextVar
import time

import httpx


class _CountedBody(httpx.AsyncByteStream):
    def __init__(self, stream: httpx.AsyncByteStream, probe: ConnectionProbe) -> None:
        self._stream = stream
        self._probe = probe

    async def __aiter__(self):
        async for chunk in self._stream:
            self._probe.record(chunk)
            yield chunk

    async def aclose(self) -> None:
        await self._stream.aclose()


class ConnectionProbe:
    """逐次观测连接。网络层只消费一次，由 HTTPX 缓存供 SDK 解析。"""

    def __init__(self) -> None:
        self.start = time.monotonic()
        self.request_ms: int | None = None
        self.headers_ms: int | None = None
        self.first_byte_ms: int | None = None
        self.content_ms: int | None = None
        self.end_ms: int | None = None
        self.status: int | None = None
        self.size = 0
        self.encoded = False
        self.invalid_json = False
        self.claimed = False
        self.duplicate = False

    def elapsed(self) -> int:
        return round((time.monotonic() - self.start) * 1000)

    def claim(self) -> None:
        # 在产生第二笔预算预留之前拦住密钥轮换或参数兼容重发。
        if self.claimed:
            self._reject_duplicate()
        self.claimed = True

    def _reject_duplicate(self) -> None:
        self.duplicate = True
        raise RuntimeError("同一次连接测试不能重复发送。")

    def install(self, client: httpx.AsyncClient) -> None:
        client.event_hooks["request"].insert(0, self._request)
        client.event_hooks["response"].insert(0, self._response)

    async def _request(self, request: httpx.Request) -> None:
        if self.request_ms is not None:
            self._reject_duplicate()
        self.request_ms = self.elapsed()

    def record(self, chunk: bytes) -> None:
        if not chunk:
            return
        self.size += len(chunk)
        if self.first_byte_ms is None:
            self.first_byte_ms = self.elapsed()
        if not self.encoded and self.content_ms is None and chunk.strip():
            self.content_ms = self.elapsed()

    async def _response(self, response: httpx.Response) -> None:
        self.status = response.status_code
        self.headers_ms = self.elapsed()
        if not response.is_success:
            return
        self.encoded = response.headers.get("content-encoding", "").lower() not in ("", "identity")
        if not response.is_stream_consumed:
            response.stream = _CountedBody(response.stream, self)
        else:
            # 模拟传输和已缓存的响应可能已经完成解码。
            self.encoded = False
            self.record(response.content)
        content = await response.aread()
        self.end_ms = self.elapsed()
        if self.encoded and content.strip():
            self.content_ms = self.end_ms
        if self.content_ms is not None:
            try:
                self.invalid_json = not isinstance(response.json(), dict)
            except (ValueError, RecursionError):
                self.invalid_json = True

    def failure_message(self) -> str | None:
        if self.status is None or not 200 <= self.status < 300:
            return None
        if self.end_ms is None:
            if self.first_byte_ms is None:
                return "已收到响应头，等待结束时仍未收到正文。"
            if self.encoded:
                return "已收到压缩数据，等待结束时正文仍不完整。"
            if self.content_ms is None:
                return "连接期间只收到空白数据，未收到模型答复。"
            return "已开始接收正文，但未完整读完。"
        if self.content_ms is None:
            return "响应已结束，正文为空或只有空白。"
        if self.invalid_json:
            return "响应已结束，但内容不是有效的 JSON 对象。"
        return None

    def snapshot(self) -> dict:
        return {
            "request_ms": self.request_ms, "headers_ms": self.headers_ms,
            "first_byte_ms": self.first_byte_ms, "content_ms": self.content_ms,
            "end_ms": self.end_ms, "status": self.status, "body_bytes": self.size,
            "encoded": self.encoded, "invalid_json": self.invalid_json,
            "repeat_blocked": self.duplicate,
        }


# 每个设置验证任务独立生效。普通对话、向量化和并发的其他测试不共用计数。
active_probe: ContextVar[ConnectionProbe | None] = ContextVar("connection_probe", default=None)
