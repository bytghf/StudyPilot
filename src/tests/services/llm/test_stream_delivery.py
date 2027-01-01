"""流式回调已发生时不重发。仅使用进程内合成事件，不读取服务商配置。"""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from deeptutor.services.llm.provider_core.base import LLMProvider, LLMResponse


class _StubProvider(LLMProvider):
    def get_default_model(self):
        return "offline"

    async def chat(self, *args, **kwargs):
        return LLMResponse(content="HTTP 503", finish_reason="error")


class StreamDeliveryTests(IsolatedAsyncioTestCase):
    async def test_already_forwarded(self):
        for key, args in (
            ("on_content_delta", ("前半段",)),
            ("on_reasoning_delta", ("正在计算",)),
            ("on_tool_args_delta", ("id", "ask_user", "{")),
        ):
            with self.subTest(key=key):
                provider = _StubProvider()
                callback = AsyncMock()

                async def fail(**kwargs):
                    await kwargs[key](*args)
                    raise TimeoutError("stream stalled")

                with patch.object(provider, "chat_stream", side_effect=fail) as stream:
                    response = await provider.chat_stream_with_retry(
                        messages=[], retry_delays=(0.001,), **{key: callback}
                    )
                self.assertEqual(response.finish_reason, "error")
                stream.assert_awaited_once()
                callback.assert_awaited_once_with(*args)

    async def test_no_text_only_replay_after_output(self):
        provider = _StubProvider()

        async def fail(**kwargs):
            await kwargs["on_content_delta"]("前半段")
            return LLMResponse(content="invalid image", finish_reason="error")

        with (
            patch.object(provider, "chat_stream", side_effect=fail) as stream,
            patch("deeptutor.services.llm.multimodal.has_image_parts", return_value=True),
        ):
            result = await provider.chat_stream_with_retry(
                messages=[], on_content_delta=AsyncMock(), allow_image_fallback=True
            )
        self.assertEqual(result.finish_reason, "error")
        stream.assert_awaited_once()

    async def test_pre_output_failure_still_retries(self):
        provider = _StubProvider()
        callback = AsyncMock()
        with patch.object(provider, "chat", wraps=provider.chat) as chat:
            result = await provider.chat_stream_with_retry(
                messages=[], retry_delays=(0.001,), on_content_delta=callback
            )
        self.assertEqual(result.finish_reason, "error")
        self.assertEqual(chat.await_count, 2)
        callback.assert_not_awaited()

    async def test_empty_callback_does_not_block_retry(self):
        provider = _StubProvider()

        async def fail(**kwargs):
            await kwargs["on_reasoning_delta"]("")
            return LLMResponse(content="HTTP 503", finish_reason="error")

        with patch.object(provider, "chat_stream", side_effect=fail) as stream:
            await provider.chat_stream_with_retry(
                messages=[], retry_delays=(0.001,), on_reasoning_delta=AsyncMock()
            )
        self.assertEqual(stream.await_count, 2)

    async def test_tool_card_only_counts_after_preview(self):
        from deeptutor.agents.loop.ask_user_drafts import AskUserDraftEmitter

        stream = SimpleNamespace(progress=AsyncMock())
        emitter = AskUserDraftEmitter(stream=stream, source="chat", stage="answer", metadata={})
        await emitter.observe(call_id="q", tool_name="ask_user", arguments="{")
        self.assertFalse(emitter.published)
        await emitter.observe(
            call_id="q",
            tool_name="ask_user",
            arguments='{"intro":"请选择","questions":[{"id":"topic","prompt":"先看哪部分？"}]}',
        )
        self.assertTrue(emitter.published)
        stream.progress.assert_awaited_once()
