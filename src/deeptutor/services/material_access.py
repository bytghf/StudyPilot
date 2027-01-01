"""逐文件云端授权。只存文件标识与不可逆目标标识，运行时按当前所有者重新判定。"""
from __future__ import annotations

import base64
import hashlib
import re
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from deeptutor.utils.secret_files import ensure_private_directory, ensure_private_file


class MaterialDenied(PermissionError):
    retryable = False
    error_code = "material_permission_denied"

    def __init__(self):
        super().__init__(
            "已阻止资料发送。请在「设置 → 通用 → 逐文件资料授权」核对文件版本、模型及用途，"
            "或取消附带资料后新建对话。来源无法确认时仅限本地处理。"
        )


def _validate_name(name, *, nested=False):
    if (not isinstance(name, str) or not name.strip() or len(name) > 1024
            or re.search(r'[\x00-\x1f\\:]', name) or (not nested and "/" in name)
            or any(part in ("", ".", "..") for part in name.split("/"))):
        raise MaterialDenied()


@dataclass(frozen=True)
class Material:
    filename: str
    sha256: str
    kb: str = ""

    def __post_init__(self):
        if self.kb != "":
            _validate_name(self.kb)
        _validate_name(self.filename, nested=bool(self.kb))
        if not isinstance(self.sha256, str) or not re.fullmatch("[0-9a-f]{64}", self.sha256):
            raise MaterialDenied()

    @classmethod
    def version(cls, filename, digest, *, kb=""):
        return cls(filename, digest, kb)

    @classmethod
    def bytes(cls, filename, data, *, kb=""):
        return cls(filename, hashlib.sha256(data).hexdigest(), kb)

    @classmethod
    def file(cls, path, *, kb=""):
        path = Path(path)
        with path.open("rb") as stream:
            return cls(path.name, hashlib.file_digest(stream, "sha256").hexdigest(), kb)

    @property
    def key(self):
        return self.kb, self.filename, self.sha256


def _endpoint(value):
    if not isinstance(value, str) or re.search(r'[\s\\?#\x00-\x1f]', value):
        raise MaterialDenied()
    try:
        url = urlsplit(value)
        host = url.hostname
        if (url.scheme not in ("https", "http") or not host or url.username is not None
                or "%" in host or url.netloc.endswith(":") or url.port == 0):
            raise MaterialDenied()
        literal = f"[{host}]" if ":" in host else host
        if url.netloc.lower() != literal + (f":{url.port}" if url.port else ""):
            raise MaterialDenied()
        port = url.port or (443 if url.scheme == "https" else 80)
        return url.scheme, host, port, url.path.rstrip("/")
    except (ValueError, UnicodeError):
        raise MaterialDenied() from None


def is_local_endpoint(endpoint):
    try:
        return _endpoint(endpoint)[1] in ("127.0.0.1", "::1", "localhost")
    except MaterialDenied:
        return False


def target_id(endpoint, model):
    if not isinstance(model, str) or not model.strip() or re.search(r"[\x00-\x1f]", model):
        raise MaterialDenied()
    parts = (*_endpoint(endpoint), model)
    return hashlib.sha256("\0".join(map(str, parts)).encode()).hexdigest()


@contextmanager
def _store():
    from deeptutor.multi_user.paths import get_owner_secrets_dir

    try:
        root = ensure_private_directory(get_owner_secrets_dir() / "materials")
        path = root / "permissions.sqlite3"
        with closing(sqlite3.connect(path, timeout=2.0)) as db, db:
            ensure_private_file(path)
            db.execute("""CREATE TABLE IF NOT EXISTS permissions (
                kb TEXT, filename TEXT, digest TEXT, target TEXT, mode TEXT,
                PRIMARY KEY(kb, filename, digest, target))""")
            yield db
    except (OSError, sqlite3.Error, RuntimeError, ValueError):
        raise MaterialDenied() from None


def change_permission(material, target, mode):
    if mode not in ("local", "excerpts", "cloud") or not (
        (mode == "local" and target == "") or re.fullmatch("[0-9a-f]{64}", target)
    ):
        raise MaterialDenied()
    with _store() as db:
        if not target:
            db.execute("DELETE FROM permissions WHERE kb=? AND filename=? AND digest=?", material.key)
        db.execute("INSERT OR REPLACE INTO permissions VALUES (?,?,?,?,?)",
                   (*material.key, target, mode))


def set_permission(material, endpoint, model, mode):
    change_permission(material, target_id(endpoint, model), mode)


def permission_rows():
    with _store() as db:
        return db.execute("SELECT kb,filename,digest,target,mode FROM permissions "
                          "ORDER BY kb,filename,digest,target").fetchall()


# Contexts nest: a parser, tool or history builder may add restrictions, never erase the caller's.
_scopes = ContextVar("material_access_scopes", default=())
_encoded = ContextVar("material_approved_encodings", default=())
_known = frozenset(("excerpt", "query", "attachment", "embedding", "vision", "parse", "chat"))


@contextmanager
def material_scope(materials, purpose="excerpt", *, verify=None, originals=None, encoded_image=None):
    refs = tuple(materials)
    if purpose not in _known or not all(isinstance(item, Material) for item in refs):
        raise MaterialDenied()
    derivatives = _encoded.get()
    if encoded_image is not None:
        if purpose != "vision" or len(refs) != 1:
            raise MaterialDenied()
        derivatives = (*derivatives, _media_digest(encoded_image))
    images = _encoded.set(derivatives)
    token = _scopes.set((*_scopes.get(), (refs, purpose, verify, originals or {})))
    try:
        yield
    finally:
        _scopes.reset(token)
        _encoded.reset(images)


def current_materials():
    return tuple(dict.fromkeys(ref for refs, _, _, _ in _scopes.get() for ref in refs))


def unresolved_sources():
    return any(not entry[0] for entry in _scopes.get())


def _text_parts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _text_parts(item)
    elif isinstance(value, dict):
        for key in ("messages", "content", "input", "text", "instructions", "extra_body", "output"):
            yield from _text_parts(value.get(key))


def _contains_full_text(path, payload):
    # A short document can fit inside a single retrieval hit.
    def compact(value):
        return "".join(value.split())

    sent = compact("".join(_text_parts(payload)))
    if not sent:
        return False
    try:
        if path.suffix.lower() == ".pdf":
            import pymupdf

            # Avoid retaining a copy of the book or even extracting all its pages.
            # A page omitted from the request rules out verbatim whole-PDF inclusion.
            found = False
            with pymupdf.open(path) as doc:
                for page in doc:
                    text = compact(page.get_text())
                    if text and text not in sent:
                        return False
                    found = found or bool(text)
            return found
        if path.suffix.lower() in {".txt", ".md", ".markdown", ".csv", ".html", ".htm"}:
            text = compact(path.read_text(encoding="utf-8-sig"))
            return bool(text and text in sent)
    except Exception:
        return True
    return False


def require_access(endpoint, model, purpose, *, materials=(), require_source=False, payload=None):
    """Re-read grants before dispatch, including on retries and model changes."""
    if is_local_endpoint(endpoint):
        return
    scopes = _scopes.get()
    extra = tuple(materials)
    # Only ordinary user text and standalone retrieval queries may be source-free.
    if not scopes and not extra and not require_source and purpose in ("chat", "query"):
        return
    if purpose not in _known or not all(isinstance(item, Material) for item in extra):
        raise MaterialDenied()
    requirements = {}
    originals = {}
    for refs, usage, verify, sources in scopes:
        originals.update(sources)
        if not refs or (verify is not None and not verify()):
            raise MaterialDenied()
        for item in refs:
            requirements[item] = requirements.get(item, False) or usage not in ("excerpt", "query")
    for item in extra:
        requirements.setdefault(item, False)
    if not requirements:
        raise MaterialDenied()
    target = target_id(endpoint, model)
    blocked = False
    with _store() as db:
        for item, processing in requirements.items():
            row = db.execute("SELECT mode FROM permissions WHERE kb=? AND filename=? "
                             "AND digest=? AND target=?", (*item.key, target)).fetchone()
            if row is None:
                # A pending item contains no bytes, text, credentials or private path.
                db.execute("INSERT OR IGNORE INTO permissions VALUES (?,?,?,'','local')", item.key)
            can_excerpt = not processing and purpose in ("excerpt", "query", "chat")
            if (can_excerpt and payload and item in originals and row and row[0] == "excerpts"
                    and _contains_full_text(originals[item], payload)):
                blocked = True
            if row is None or not (row[0] == "cloud" or (row[0] == "excerpts" and can_excerpt)):
                blocked = True
    if blocked:
        raise MaterialDenied()


def _media_digest(value):
    if not isinstance(value, str) or not value.startswith("data:") or ";base64," not in value:
        raise MaterialDenied()
    try:
        raw = base64.b64decode(value.split(";base64,", 1)[1], validate=True)
    except ValueError:
        raise MaterialDenied() from None
    return hashlib.sha256(raw).hexdigest()


def _media_blocks(value):
    if isinstance(value, (list, tuple)):
        for part in value:
            yield from _media_blocks(part)
    elif isinstance(value, dict):
        if value.get("type") in ("image", "image_url", "file", "input_image", "input_file", "document"):
            url = value.get("image_url") or value.get("file_data")
            if isinstance(url, dict):
                url = url.get("url")
            source = value.get("source")
            if isinstance(source, dict) and source.get("type") == "base64":
                url = "data:application/octet-stream;base64," + str(source.get("data") or "")
            yield url
        for key in ("content", "messages", "input", "parts", "extra_body", "output"):
            yield from _media_blocks(value.get(key))


def check_model_request(endpoint, request):
    """Use the actual SDK destination and final model, before any cost reservation."""
    override = request.get("extra_body") or {}
    if not isinstance(override, dict):
        raise MaterialDenied()
    media = list(_media_blocks(request))
    purpose = "vision" if media else "chat"
    if media and not is_local_endpoint(endpoint):
        images = {_media_digest(url) for url in media}
        allowed = {ref.sha256 for ref in current_materials()} | set(_encoded.get())
        if not images.issubset(allowed):
            raise MaterialDenied()
        # 当前显式附件仍要求完整处理授权。只有它们构成全部图片时，
        # 同轮另附的知识库文字才可按片段核验，且仍须拦截整份原文。
        attachments = {
            ref.sha256 for refs, usage, _, _ in _scopes.get() if usage == "attachment"
            for ref in refs if not ref.kb
        }
        if images.issubset(attachments) and not any(
            ref.kb and ref.sha256 in images for ref in current_materials()
        ):
            purpose = "chat"
    model = request.get("model")
    if _scopes.get() and override.get("model", model) != model:
        raise MaterialDenied()
    require_access(endpoint, model, purpose, require_source=bool(media), payload=request)
