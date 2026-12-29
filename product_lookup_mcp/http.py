"""Streamable HTTP transport with a shared-token check."""

from __future__ import annotations

import hmac

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from product_lookup_mcp.config import Settings

MIN_SECRET = 24


class BearerAuth:
    """ASGI middleware: every HTTP request needs "Authorization: Bearer <token>"."""

    def __init__(self, app, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            got = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.expected):
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-length", b"0")]})
                await send({"type": "http.response.body", "body": b""})
                return
        await self.app(scope, receive, send)


def build_app(mcp: FastMCP, settings: Settings):
    token = settings.http_token
    # Without a token the only protection is a long secret path.
    if token and len(token) < MIN_SECRET:
        raise SystemExit(f"PRODUCT_LOOKUP_HTTP_TOKEN must be at least {MIN_SECRET} characters")
    if not token and len(settings.http_path) < MIN_SECRET:
        raise SystemExit("HTTP mode needs PRODUCT_LOOKUP_HTTP_TOKEN or a long secret PRODUCT_LOOKUP_HTTP_PATH")

    hosts = [h.strip() for h in settings.allowed_hosts.split(",") if h.strip()]
    mcp.settings.streamable_http_path = settings.http_path
    mcp.settings.stateless_http = True
    mcp.settings.json_response = True
    mcp.settings.transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:*", "localhost:*", *hosts],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*", "https://claude.ai"],
    )
    app = mcp.streamable_http_app()
    return BearerAuth(app, token) if token else app


def run_http(mcp: FastMCP, settings: Settings) -> None:
    uvicorn.run(build_app(mcp, settings), host=settings.http_host, port=settings.http_port, access_log=False)
