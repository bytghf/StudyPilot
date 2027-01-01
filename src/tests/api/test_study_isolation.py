"""Negative tests with synthetic credentials. Never use a personal key or account."""
from dataclasses import replace
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from deeptutor.api.study_boundary import StudyLocalBoundary, FRONTEND, BACKEND
from deeptutor.api.routers.study_key import router
from deeptutor.services import study_deepseek as provider
from deeptutor.services.llm import config
from deeptutor.services.session.turns import deepseek_study as tutor

ROOT = Path(__file__).resolve().parents[2]


class Isolation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(provider, "KEY_FILE", self.tmp / "active/deepseek.dpapi"))
        self.key = "sk-" + uuid4().hex
        self.other = "sk-" + uuid4().hex
        self.decoys = {name: self.other for name in (
            "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "LLM_API_KEY", "CODEX_API_KEY",
            "DEEPTUTOR_OPENAI_API_KEY", "NEXT_PUBLIC_DEEPSEEK_API_KEY",
            "OPENAI_ORG_ID", "OPENAI_PROJECT_ID", "OPENAI_BASE_URL", "NODE_OPTIONS",
            "HTTPS_PROXY", "DEEPTUTOR_API_BASE_URL", "GITHUB_TOKEN", "CHATGPT_TOKEN",
        )}
        fake = self.tmp / "other"
        fake.mkdir()
        (fake / "auth.json").write_text(self.other, encoding="utf8")
        self.decoys["CODEX_HOME"] = str(fake)
        self.enterContext(patch.dict(os.environ, self.decoys))
        config.clear_llm_config_cache()
        self.addCleanup(config.clear_llm_config_cache)

    def test_child_environment(self):
        launcher = runpy.run_path(str(ROOT / ".vscode/studypilot.py"))
        clean = launcher["child_environment"](self.tmp, dict(self.decoys, Path="ok"))
        self.assertEqual(clean["Path"], "ok")
        web = launcher["web_env"](os.environ, ".next-sp-a")
        for env in (clean, web):
            external = self.decoys.keys() - {"CODEX_HOME", "DEEPTUTOR_API_BASE_URL"}
            self.assertFalse(external & env.keys())
            self.assertNotIn(self.other, str(env))
            self.assertNotEqual(env["CODEX_HOME"], self.decoys["CODEX_HOME"])
        self.assertEqual(web["DEEPTUTOR_API_BASE_URL"], "http://" + BACKEND)
        self.assertEqual(launcher["URL"], "http://" + FRONTEND + "/chat")

    async def test_no_cli_or_account_discovery(self):
        from deeptutor.services.subagent import registry, models, codex
        from deeptutor.services.codex_auth.service import get_codex_oauth_service, deliver_codex_oauth_callback
        from deeptutor.services.codex_auth import CodexAuthError
        from deeptutor.services.search.source_filter import resolve_moderation_api_key
        with (patch("subprocess.Popen", side_effect=AssertionError),
              patch("asyncio.create_subprocess_exec", side_effect=AssertionError),
              patch("pathlib.Path.read_text", side_effect=AssertionError)):
            self.assertIsNone(registry.get_backend("codex"))
            self.assertFalse(hasattr(codex, "CodexBackend"))
            self.assertEqual(await registry.detect_all(), [])
            self.assertEqual(await models.list_backend_options(), [])
            with self.assertRaises(ValueError):
                await models.sync_backend_options("codex")
            self.assertEqual(resolve_moderation_api_key(), "")
            with self.assertRaises(CodexAuthError):
                get_codex_oauth_service()
            with self.assertRaises(CodexAuthError):
                await deliver_codex_oauth_callback(None, None, None)

    async def test_never_use_another_instance_or_environment(self):
        # A decryptable key is present nearby, in a different installation.
        with patch.object(provider, "KEY_FILE", self.tmp / "other/deepseek.dpapi"):
            provider.save_key(self.other)
            self.assertEqual(provider.read_key(), self.other)
        with patch.object(tutor.httpx, "AsyncClient", side_effect=AssertionError):
            for state in ("missing", "plaintext", "removed"):
                if state == "plaintext":
                    provider.KEY_FILE.parent.mkdir()
                    provider.KEY_FILE.write_text(self.other, encoding="ascii")
                if state == "removed":
                    provider.save_key(self.key)
                    provider.save_key("")
                for task in ({}, {"identify": True}, {"maintenance": True}):
                    with self.assertRaisesRegex(RuntimeError, "API Key"):
                        await tutor.answer("sample", **task)

    async def test_sdk_and_pooled_clients(self):
        from deeptutor.runtime.agentic.client import LLMClientConfig, build_openai_client
        from deeptutor.services.llm.provider_factory import get_runtime_provider, close_runtime_provider_pool
        from deeptutor.services.llm.openai_http_client import openai_sdk_client_kwargs
        provider.save_key(self.key)
        c = config.get_llm_config()
        provider.check_provider(c)
        cfg = LLMClientConfig("deepseek", provider.MODEL, self.key, provider.ORIGIN)
        config.initialize_environment()
        config._set_openai_env_vars(self.key, provider.ORIGIN, source="test")
        for change in (dict(binding="openai"), dict(api_key=self.other),
                       dict(api_key=[self.key, self.other]), dict(base_url="https://example.invalid"),
                       dict(extra_headers={"Authorization": self.other})):
            with self.assertRaises(RuntimeError):
                build_openai_client(replace(cfg, **change))
            with self.assertRaises(RuntimeError):
                get_runtime_provider(replace(c, **change))
        with self.assertRaises(RuntimeError):
            openai_sdk_client_kwargs(api_key=self.key, base_url="https://example.invalid")
        with self.assertRaises(RuntimeError):
            get_runtime_provider(replace(c, effective_url="https://example.invalid"))
        with patch("socket.socket.connect", side_effect=AssertionError):
            get_runtime_provider(c)
            provider.save_key("")
            with self.assertRaises(RuntimeError):
                get_runtime_provider(c)
            await close_runtime_provider_pool()
        for k, v in self.decoys.items():
            self.assertEqual(os.environ[k], v)

    def test_local_boundary_and_key_form(self):
        app = FastAPI()
        app.include_router(router)
        app.add_middleware(StudyLocalBoundary)
        client = TestClient(app, base_url="http://" + BACKEND, client=("127.0.0.1", 8900))
        headers = {"origin": "http://" + FRONTEND, "x-studypilot": "local-key"}
        for bad in ({"origin": "https://example.invalid"}, {"origin": "null"},
                    {"origin": "http://127.0.0.1:3782"}, {"host": "example.invalid"},
                    {"sec-fetch-site": "cross-site"}, {"x-deeptutor-frontend-host": "example.invalid"}):
            res = client.put("/deepseek", headers=headers | bad, json={"key": self.key})
            self.assertEqual(res.status_code, 403)
            self.assertNotIn(self.key, res.text)
        self.assertFalse(provider.read_key())
        wrong = "sk-proj-" + uuid4().hex
        self.assertEqual(client.put("/deepseek", headers=headers, json={"key": wrong}).status_code, 400)
        self.assertEqual(client.put("/deepseek", headers=headers, json={"key": self.key}).status_code, 204)
        self.assertNotIn(self.key, client.get("/deepseek").text)
        for path in ("/api/subagents", "/api/imports", "/api/auth/openai-codex/callback",
                     "/api/settings/providers/openai-codex/oauth/start", "/api/space/cli-apps"):
            @app.get(path)
            def placeholder():
                return True
            self.assertEqual(client.get(path).status_code, 404)
        with self.assertRaises(WebSocketDisconnect) as error:
            with client.websocket_connect("ws://" + BACKEND + "/ws", headers={"origin": "null"}):
                self.fail("untrusted WebSocket accepted")
        self.assertEqual(error.exception.code, 1008)
