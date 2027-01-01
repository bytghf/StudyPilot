"""StudyPilot：使用 Windows 当前用户 DPAPI 保护模型凭据。"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import json
import sys
from typing import Any


PREFIX = "studypilot:dpapi:v1:"
_UI_FORBIDDEN = 0x01


class CatalogCredentialError(RuntimeError):
    """凭据无法安全读写时停止操作，而非回退成明文。"""


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def supported() -> bool:
    return sys.platform == "win32"


def _dpapi(data: bytes, *, decrypt: bool) -> bytes:
    if not supported():
        raise CatalogCredentialError("此凭据需要原 Windows 用户解密，请重新配置密钥。")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.POINTER(_DataBlob)
    protect = crypt.CryptProtectData
    protect.argtypes = [pointer, wintypes.LPCWSTR, pointer, ctypes.c_void_p,
                        ctypes.c_void_p, wintypes.DWORD, pointer]
    protect.restype = wintypes.BOOL
    unprotect = crypt.CryptUnprotectData
    unprotect.argtypes = [pointer, ctypes.c_void_p, pointer, ctypes.c_void_p,
                          ctypes.c_void_p, wintypes.DWORD, pointer]
    unprotect.restype = wintypes.BOOL
    free = kernel.LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    backing = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    incoming = _DataBlob(len(data), backing)
    outgoing = _DataBlob()
    try:
        function = unprotect if decrypt else protect
        if not function(ctypes.byref(incoming), None, None, None, None,
                        _UI_FORBIDDEN, ctypes.byref(outgoing)):
            raise CatalogCredentialError("Windows 凭据保护失败，请检查当前 Windows 用户及系统配置。")
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        ctypes.memset(backing, 0, len(data))
        if outgoing.pbData:
            ctypes.memset(outgoing.pbData, 0, outgoing.cbData)
            free(ctypes.cast(outgoing.pbData, ctypes.c_void_p))


def is_protected(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def protect_value(value: Any) -> str:
    data = json.dumps(value, ensure_ascii=False).encode("utf-8")
    return PREFIX + base64.b64encode(_dpapi(data, decrypt=False)).decode("ascii")


def unprotect_value(value: str) -> Any:
    try:
        blob = base64.b64decode(value[len(PREFIX):], validate=True)
        if not blob:
            raise ValueError("empty encrypted credential")
        decoded = json.loads(_dpapi(blob, decrypt=True).decode("utf-8"))
        if not isinstance(decoded, (str, dict, list)):
            raise ValueError("invalid encrypted credential type")
        return decoded
    except CatalogCredentialError:
        raise
    except (ValueError, UnicodeError) as exc:
        raise CatalogCredentialError("加密凭据无效，未覆盖原配置。") from None
