"""单份 PDF 框选的模型能力须与授权前校验保持一致。"""

from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from deeptutor.multi_user import model_access
from deeptutor.services.llm import capabilities
from deeptutor.services.llm.multimodal import (
    ImageInputError,
    check_chat_attachments,
    require_region_vision,
)
from deeptutor.services.model_selection.llm import list_llm_options


def _catalog():
    return {"services": {"llm": {"profiles": [
        {"id": "a", "binding": "ollama", "api_key": "not-a-real-key", "models": [
            {"id": "default", "model": "math-sample"},
            {"id": "vision", "model": "math-sample", "capabilities": {"vision": True}},
        ]},
        {"id": "b", "binding": "openai", "models": [
            {"id": "text", "model": "deepseek-flash", "capabilities": {"vision": False}},
        ]},
        {"id": "c", "binding": "unknown-provider", "models": [
            {"id": "unknown", "model": "unknown-model"},
        ]},
    ]}}}


class ChatVisionOptionsTest(TestCase):
    def test_same_name_does_not_inherit_another_config(self):
        with patch.object(capabilities, "_CATALOG_OVERRIDES", {}):
            capabilities.set_catalog_capability_overrides([("ollama", "math-sample", {"vision": True})])
            rows = list_llm_options(_catalog())["options"]
            self.assertTrue(rows[0]["supports_vision"])
            self.assertEqual([r.get("chat_supports_vision") for r in rows], [False, True, False, None])
            self.assertNotIn("not-a-real-key", str(rows))
            for row in rows[:3]:
                config = SimpleNamespace(
                    declared_vision=row.get("declared_vision"), binding=row["provider"], model=row["model"]
                )
                image = SimpleNamespace(type="image")
                if row["chat_supports_vision"]:
                    require_region_vision(config)
                    self.assertEqual(check_chat_attachments(config, [image]), [image])
                else:
                    with self.assertRaises(ImageInputError):
                        require_region_vision(config)
                    with self.assertRaises(ImageInputError):
                        check_chat_attachments(config, [image])

    def test_restricted_user_sees_only_granted_models(self):
        grants = {"models": {"llm": [{"profile_id": "a", "model_ids": ["default", "vision"]}]}}
        with (
            patch.object(model_access, "get_current_user", return_value=SimpleNamespace(id="u", is_admin=False)),
            patch.object(model_access, "admin_catalog", return_value=_catalog()),
            patch.object(model_access, "load_grant", return_value=grants),
            patch("deeptutor.multi_user.personal_models.personal_llm_rows", return_value=[]),
        ):
            rows = model_access.allowed_llm_options()["options"]
        self.assertEqual([(r["model_id"], r["chat_supports_vision"]) for r in rows],
                         [("default", False), ("vision", True)])
        self.assertNotIn("not-a-real-key", str(rows))

    def test_runtime_provider_detection_precedes_openai_default(self):
        profile = _catalog()["services"]["llm"]["profiles"][0]
        profile.update(binding="deepseek", base_url="http://127.0.0.1:11434/v1")
        options = list_llm_options({"services": {"llm": {"profiles": [profile]}}})["options"]
        self.assertEqual([row["chat_supports_vision"] for row in options], [False, True])
        self.assertNotIn("127.0.0.1", str(options))

    def test_historical_image_does_not_block_text(self):
        config = SimpleNamespace(declared_vision=False, binding="deepseek", model="deepseek-flash")
        historical = SimpleNamespace(type="image", historical=True)
        text = SimpleNamespace(type="text")
        self.assertEqual(check_chat_attachments(config, [historical, text]), [text])


class RegionAuthorizationOrderTest(IsolatedAsyncioTestCase):
    async def _run_turn(self, selection, vision, valid_document=True):
        import os
        import tempfile

        from deeptutor.app.container import RuntimeRegistry
        from deeptutor.app.service import TurnApplicationService
        from deeptutor.runtime.coordination import MemoryCoordinator
        from deeptutor.services import material_access
        from deeptutor.services.path_service import PathService
        from deeptutor.services.session import material_context
        from deeptutor.services.session.sqlite_store import SQLiteSessionStore

        doc = {"kb_name": "course", "source_path": "样题.pdf", "source_hash": "f" * 64}
        payload = {"content": "补充条件", "knowledge_bases": ["course"],
                   "kb_document_scope": {**doc, "selection": selection}}
        config = SimpleNamespace(binding="deepseek", model="deepseek-flash", declared_vision=vision)
        ref = material_access.Material(doc["source_path"], doc["source_hash"], doc["kb_name"])
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)
            documents = ({ref: path / "样题.pdf"}, lambda: True,
                         {"kb_document_scope": doc if valid_document else {}})
            store = SQLiteSessionStore(path / "test.db")
            coordinator = MemoryCoordinator(lease_ttl_seconds=30)
            registry = RuntimeRegistry(coordinator, "region-test")
            service = TurnApplicationService(SimpleNamespace(get=lambda: store), registry, coordinator)
            with (
                patch.dict(os.environ, {"DEEPTUTOR_HOME": td}),
                patch.object(PathService, "_instance", PathService(workspace_root=path / "data")),
                patch("deeptutor.services.llm.config.get_llm_config", return_value=config),
                patch.object(material_context, "collect_documents", return_value=documents),
                patch.object(material_context, "check_selection", side_effect=material_access.MaterialDenied) as check,
                patch.object(material_access, "material_scope", wraps=material_access.material_scope) as scope,
                patch.object(material_context, "resolve_reader_selection") as crop,
            ):
                _, turn = await service.start_turn(payload)
                running = registry.get(store)._executions.get(turn["id"])
                events = [e async for e in service.subscribe_turn(turn["id"])]
                if running and running.task:
                    await running.task
                crop.assert_not_called()
                error = next(e for e in events if e["type"] == "error")
                self.assertIs(error["metadata"]["retryable"], False)
                return error["metadata"]["error_code"], check.call_count, scope.call_count

    async def test_region_on_text_model_fails_before_vision_grant(self):
        region = {"kind": "region", "page": 1, "rect": [0.1, 0.1, 0.8, 0.8]}
        self.assertEqual(await self._run_turn(region, False), ("image_input_unsupported", 0, 0))

    async def test_vision_model_still_needs_permission(self):
        region = {"kind": "region", "page": 1, "rect": [0.1, 0.1, 0.8, 0.8]}
        self.assertEqual(await self._run_turn(region, True), ("material_permission_denied", 1, 1))

    async def test_text_still_follows_text_permission(self):
        text = {"kind": "text", "page": 1, "start": 0, "end": 3}
        self.assertEqual(await self._run_turn(text, False), ("material_permission_denied", 1, 0))

    async def test_invalid_document_denied_before_vision(self):
        region = {"kind": "region", "page": 1, "rect": [0.1, 0.1, 0.8, 0.8]}
        self.assertEqual(await self._run_turn(region, False, False), ("material_permission_denied", 0, 0))
