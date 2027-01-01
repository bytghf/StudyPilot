"""One local DeepSeek credential. No environment, cloud-login or provider fallback."""
from pathlib import Path
import os
import tempfile

MODEL = "deepseek-flash"
ORIGIN = "https://api.deepseek.com"
KEY_FILE = Path(__file__).resolve().parents[3] / "data/launcher01/deepseek.dpapi"


def _valid(key):
    return isinstance(key, str) and key.isascii() and key.isprintable() and (
        key.startswith("sk-") and 12 <= len(key) <= 256 and " " not in key
    )


def save_key(key):
    from .config import catalog_crypto
    if KEY_FILE.resolve() != KEY_FILE:
        raise ValueError("密钥目录不允许重定向。")
    if key == "":
        KEY_FILE.unlink(missing_ok=True)
        return
    if not _valid(key):
        raise ValueError("请检查 DeepSeek API Key 格式。")
    protected = catalog_crypto.protect_value(key)
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=KEY_FILE.parent, delete=False) as temp:
        temp.write(protected.encode("ascii"))
    try:
        os.replace(temp.name, KEY_FILE)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def read_key():
    from .config import catalog_crypto
    if KEY_FILE.resolve() != KEY_FILE or not KEY_FILE.is_file():
        return ""
    try:
        value = KEY_FILE.read_text("ascii")
        if catalog_crypto.is_protected(value):
            key = catalog_crypto.unprotect_value(value)
            if _valid(key):
                return key
    except (OSError, ValueError, catalog_crypto.CatalogCredentialError):
        pass
    return ""


def require_key():
    key = read_key()
    if not key:
        raise RuntimeError("请在设置的「DeepSeek」页面填写你自己的 API Key。")
    return key


def catalog(empty):
    """Supply only the built-in profile, including for secondary tasks."""
    key = read_key()
    if key:
        empty["services"]["llm"] = {
            "active_profile_id": "deepseek", "active_model_id": MODEL,
            "profiles": [{
                "id": "deepseek", "name": "DeepSeek", "binding": "deepseek",
                "provider": "deepseek", "base_url": ORIGIN, "api_key": key,
                "models": [{"id": MODEL, "model": MODEL, "name": MODEL}],
            }],
        }
        empty["services"]["task"]["mode"] = "inherit"
    return empty


def check_provider(config):
    if (config.model != MODEL or (config.provider_name or config.binding) != "deepseek"
            or str(config.effective_url or config.base_url or "").rstrip("/") not in (ORIGIN, ORIGIN + "/v1")
            or config.get_api_key() != require_key() or config.extra_headers):
        raise RuntimeError("本版本仅支持本机配置的 DeepSeek 官方接口。")
