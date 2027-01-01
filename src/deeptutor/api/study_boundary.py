"""Browser boundary for the Windows single-user edition. This is not OS isolation."""
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import Response

FRONTEND = "127.0.0.1:3783"
BACKEND = "127.0.0.1:8002"
ORIGINS = ("http://" + FRONTEND, "http://" + BACKEND)

# No local agent discovery, account imports, external tools or provider configuration.
_DISABLED = (
    "/api/subagents", "/api/imports", "/api/auth/openai-codex",
    "/api/settings/providers", "/api/settings/tests", "/api/settings/mcp",
    "/api/settings/voice", "/api/space/mcp", "/api/space/cli-apps", "/api/plugins",
    "/api/system/test", "/api/system/update",
)


def allowed(scope):
    headers = Headers(scope=scope)
    peer = scope.get("client")
    if not peer or peer[0] not in ("127.0.0.1", "::1"):
        return False
    if any(len(headers.getlist(h)) > 1 for h in ("host", "origin", "x-deeptutor-frontend-host")):
        return False
    if headers.get("host") not in (FRONTEND, BACKEND):
        return False
    if headers.get("x-deeptutor-frontend-host", FRONTEND) != FRONTEND:
        return False
    origin = headers.get("origin")
    if origin is not None and origin not in ORIGINS:
        return False
    if headers.get("sec-fetch-site") == "cross-site":
        return False
    if "referer" in headers:
        try:
            ref = urlsplit(headers["referer"])
        except ValueError:
            return False
        if ref.scheme != "http" or ref.netloc not in (FRONTEND, BACKEND):
            return False
    if scope["type"] == "websocket" and origin is None:
        return False
    return True


class StudyLocalBoundary:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            path = scope["path"]
            disabled = any(path == p or path.startswith(p + "/") for p in _DISABLED)
            if disabled or not allowed(scope):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await Response(status_code=404 if disabled else 403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
