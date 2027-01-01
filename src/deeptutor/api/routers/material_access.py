"""Authenticated owner-scoped settings. The browser cannot choose an arbitrary endpoint."""
from __future__ import annotations

from copy import deepcopy
from importlib import import_module
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.multi_user.context import get_current_user
from deeptutor.multi_user.model_access import allowed_llm_options
from deeptutor.services.config import get_model_catalog_service
from deeptutor.services.config.provider_runtime import (
    resolve_embedding_runtime_config,
    resolve_llm_runtime_config,
)
from deeptutor.services.material_access import (
    Material, MaterialDenied, change_permission, is_local_endpoint, permission_rows, target_id,
)

router = APIRouter()


class PermissionChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    filename: str = Field(min_length=1, max_length=1024)
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    kb: str = Field(default="", max_length=255)
    target_id: str = Field(max_length=64)
    mode: Literal["local", "excerpts", "cloud"]


def _targets():
    targets = {}

    def add(endpoint, model, kind):
        if not endpoint or is_local_endpoint(endpoint):
            return
        key = target_id(endpoint, model)
        title = {"llm": "对话或识图", "embedding": "向量", "parse": "解析"}[kind]
        host = urlsplit(endpoint).hostname
        if key in targets:
            if title not in targets[key]["label"]:
                targets[key]["label"] += "、" + title
            return
        # Never expose credentials, query strings or private routing paths.
        targets[key] = {"id": key, "service": kind,
                        "label": f"{model} · {host} · {title} · {key[:8]}"}

    catalog = get_model_catalog_service().load()
    admin = get_current_user().is_admin
    allowed = None if admin else {(item["profile_id"], item["model_id"])
                                  for item in allowed_llm_options().get("options", [])}
    for kind in ("llm", "embedding"):
        service = catalog.get("services", {}).get(kind) or {}
        for profile in service.get("profiles") or []:
            for model in profile.get("models") or []:
                ids = profile.get("id"), model.get("id")
                if not all(ids) or (allowed is not None and (kind != "llm" or ids not in allowed)):
                    continue
                try:
                    if kind == "llm":
                        resolved = resolve_llm_runtime_config(
                            catalog, llm_selection={"profile_id": ids[0], "model_id": ids[1]}
                        )
                    else:
                        configured = deepcopy(catalog)
                        configured["services"][kind].update(active_profile_id=ids[0], active_model_id=ids[1])
                        resolved = resolve_embedding_runtime_config(configured)
                    add(resolved.effective_url or resolved.base_url, resolved.model, kind)
                except (AttributeError, TypeError, ValueError, MaterialDenied):
                    continue
    if admin:
        for name, attr, version in (
            ("docling", "api_base_url", None), ("tika", "server_url", None),
            ("mineru", "api_base_url", "model_version"), ("paddle", "base_url", "model"),
        ):
            try:
                module = import_module(f"deeptutor.services.parsing.engines.{name}.config")
                config = getattr(module, f"resolve_{name}_config")()
                model = f"{name}/{getattr(config, version)}" if version else name
                add(getattr(config, attr), model, "parse")
            except (ImportError, AttributeError, ValueError, MaterialDenied):
                continue
    return targets


def _view(targets):
    files = {}
    for kb, name, digest, target, mode in permission_rows():
        entry = files.setdefault((kb, name, digest), {
            "kb": kb, "filename": name, "sha256": digest, "grants": [],
        })
        if target and mode in ("excerpts", "cloud"):
            label = targets.get(target, {}).get("label", "已停用的模型 · " + target[:8])
            entry["grants"].append({"target_id": target, "mode": mode, "label": label})
    return {"targets": list(targets.values()), "files": list(files.values())}


@router.get("/material-access")
def read_material_access():
    try:
        return _view(_targets())
    except Exception:
        raise HTTPException(503, "暂时无法读取资料授权，云端处理保持关闭。") from None


@router.put("/material-access")
def update_material_access(change: PermissionChange):
    try:
        ref = Material(change.filename, change.sha256, change.kb)
        targets = _targets()
        if change.mode != "local":
            target = targets.get(change.target_id)
            if not target:
                raise HTTPException(409, "该模型已变更或不可用，请刷新后重新选择。")
            if change.mode == "excerpts" and target["service"] == "parse":
                raise HTTPException(400, "仅允许相关片段时不能进行云端解析。")
        change_permission(ref, change.target_id, change.mode)
        return _view(targets)
    except HTTPException:
        raise
    except MaterialDenied:
        raise HTTPException(400, "文件标识无效或无法保存授权，请检查后重试。") from None
    except Exception:
        raise HTTPException(503, "暂时无法更新资料授权，请刷新后核对。") from None
