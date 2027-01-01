"""提供与引用摘要相符的原件。普通文件浏览仍由原有路由处理。"""

import hashlib
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import anyio
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
from starlette.types import Receive, Scope, Send


def _snapshot(source: Path, copy: Path, expected: str) -> None:
    # 校验和传输使用同一份快照，防止校验后同名文件被替换。
    digest = hashlib.sha256()
    try:
        with source.open("rb") as src, copy.open("xb") as dst:
            for block in iter(lambda: src.read(1024 * 1024), b""):
                digest.update(block)
                dst.write(block)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="引用的资料已移除。") from exc
    if digest.hexdigest() != expected:
        raise HTTPException(
            status_code=409, detail="这条引用对应的资料版本已失效。请重新检索当前版本。"
        )


class VersionedFileResponse(Response):
    """仅在发送期间保留临时文件，交由 Starlette 处理 PDF 的范围请求。"""

    def __init__(self, source: Path, digest: str, media_type: str):
        if not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
            raise HTTPException(status_code=422, detail="无效的资料版本摘要。")
        super().__init__(media_type=media_type)
        self.source = source
        self.digest = digest.lower()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        with TemporaryDirectory(prefix="dt-ref-") as directory:
            copy = Path(directory) / "document"
            await anyio.to_thread.run_sync(_snapshot, self.source, copy, self.digest)
            response = FileResponse(
                copy,
                filename=self.source.name,
                media_type=self.media_type,
                content_disposition_type="inline",
                headers={
                    "Cache-Control": "private, no-store",
                    "X-Content-Type-Options": "nosniff",
                    "X-Source-Document-ID": self.digest,
                    "ETag": f'"{self.digest}"',
                },
            )
            # 文件必须在响应返回前读完，不能将路径移交服务器稍后发送。
            extensions = dict(scope.get("extensions", {}))
            extensions.pop("http.response.pathsend", None)
            await response({**scope, "extensions": extensions}, receive, send)
