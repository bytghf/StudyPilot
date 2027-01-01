"""Local settings only. Never return credential values or echo submitted form fields."""
from fastapi import APIRouter, HTTPException, Request, Response
from deeptutor.services import study_deepseek as provider

router = APIRouter()


@router.get("/deepseek")
def status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"model": provider.MODEL, "configured": bool(provider.read_key())}


@router.put("/deepseek")
async def configure(request: Request):
    if (not request.client or request.client.host not in ("127.0.0.1", "::1")
            or request.headers.get("origin") != "http://127.0.0.1:3783"
            or request.headers.get("host") not in ("127.0.0.1:8002", "127.0.0.1:3783")
            or request.headers.get("x-studypilot") != "local-key"
            or request.headers.get("content-type") != "application/json"):
        raise HTTPException(403, "请从本机 StudyPilot 设置页配置。")
    try:
        data = await request.json()
        if not isinstance(data, dict) or set(data) != {"key"} or not isinstance(data["key"], str):
            raise ValueError
        provider.save_key(data["key"])
    except (UnicodeError, ValueError):
        raise HTTPException(400, "请输入有效的 DeepSeek API Key。") from None
    except (OSError, RuntimeError):
        raise HTTPException(500, "无法安全保存，请检查本机 Windows 用户与目录权限。") from None
    from deeptutor.services.llm.provider_factory import reset_runtime_provider_pool
    from deeptutor.services.llm.config import clear_llm_config_cache
    clear_llm_config_cache()
    reset_runtime_provider_pool()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
