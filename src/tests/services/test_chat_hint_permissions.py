"""Automatic follow-up suggestions must not forward document-derived history."""
import unittest
from unittest.mock import AsyncMock, Mock, patch

from deeptutor.services import chat_hints, session
from deeptutor.services.settings import starter_settings


class ChatHintAccessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        chat_hints._cache.clear()
        chat_hints._inflight.clear()
        self.addCleanup(chat_hints._cache.clear)
        self.enterContext(patch.object(starter_settings, "ask_hint_enabled", return_value=True))

    async def check_hint(self, risk):
        snapshot = {"materialSources": [], "materialUnresolved": False}
        user = {"role": "user", "content": "继续", "metadata": {"request_snapshot": snapshot}}
        answer = {"role": "assistant", "content": "上次回答"}
        plain = {"role": "user", "content": "再解释", "metadata": {"request_snapshot": dict(snapshot)}}
        rows = [user, answer] + [plain, answer] * chat_hints._HISTORY_TURNS
        store = Mock(get_session_with_messages=AsyncMock(return_value={"messages": rows}))
        self.enterContext(patch.object(session, "get_session_store", return_value=store))
        llm = AsyncMock(return_value="Show me another example")
        self.enterContext(patch.object(chat_hints, "_call_llm", llm))
        self.enterContext(patch.object(chat_hints, "_response_language", return_value="en"))
        assert (await chat_hints.get_ask_hint("test"))["hint"]
        if risk == "legacy":
            user["metadata"] = {}
        elif risk == "photo":
            user["attachments"] = [{"filename": "图片.png"}]
        else:
            snapshot.update({
                "source": {"materialSources": [{"filename": "甲卷.pdf"}]},
                "unresolved": {"materialUnresolved": True},
                "selection": {"readingReferences": ["摘选"]},
                "library": {"knowledgeBases": ["life02"]},
            }[risk])
        assert (await chat_hints.get_ask_hint("test"))["hint"] == ""
        assert (await chat_hints.get_ask_hint("fresh"))["hint"] == ""
        llm.assert_awaited_once()

    async def test_legacy(self):
        await self.check_hint("legacy")

    async def test_source(self):
        await self.check_hint("source")

    async def test_photo(self):
        await self.check_hint("photo")

    async def test_unresolved(self):
        await self.check_hint("unresolved")

    async def test_selection(self):
        await self.check_hint("selection")

    async def test_library(self):
        await self.check_hint("library")
