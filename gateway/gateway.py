"""One MCP endpoint over product-lookup and Drebedengi."""

import hmac
import os

import uvicorn
from fastmcp.server import create_proxy

TOKEN = os.environ["GATEWAY_TOKEN"]
if len(TOKEN) < 24:
    raise SystemExit("GATEWAY_TOKEN must be at least 24 characters")


def backend(url: str, token: str) -> dict:
    return {"url": url, "transport": "http", "headers": {"Authorization": f"Bearer {token}"}}


config = {
    "mcpServers": {
        "lookup": backend(os.environ["LOOKUP_URL"], os.environ["LOOKUP_TOKEN"]),
        "dd": backend(os.environ["DD_URL"], os.environ["DD_TOKEN"]),
    }
}


class BearerAuth:
    def __init__(self, app):
        self.app = app
        self.expected = f"Bearer {TOKEN}".encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            got = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.expected):
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-length", b"0")]})
                await send({"type": "http.response.body", "body": b""})
                return
        await self.app(scope, receive, send)


app = BearerAuth(create_proxy(config, name="gateway").http_app(path="/mcp", stateless_http=True))

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("GATEWAY_PORT", "8001")), access_log=False)
