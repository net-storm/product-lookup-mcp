"""MCP gateway combining Product Lookup and Drebedengi."""

import asyncio
import hmac
import os
import time

import uvicorn
from fastmcp import Client, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.server import create_proxy
from fastmcp.server.providers.proxy import ProxyClient, ProxyProvider


TOKEN = os.environ["GATEWAY_TOKEN"]

if len(TOKEN) < 24:
    raise SystemExit("GATEWAY_TOKEN must be at least 24 characters")


class StickyProxyProvider(ProxyProvider):
    """Keeps the last successful tool list of a rate-limited backend."""

    TTL = 3600   # refresh the list once an hour
    RETRY = 300  # after a failed refresh, wait 5 minutes

    def __init__(self, factory):
        super().__init__(factory)
        self._saved = None
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def _list_tools(self):
        async with self._lock:
            if self._saved is None or time.monotonic() >= self._expires:
                try:
                    self._saved = await super()._list_tools()
                    self._expires = time.monotonic() + self.TTL
                except Exception as e:
                    if self._saved is None:
                        raise
                    print("DD list_tools failed, using cache:", e, flush=True)
                    self._expires = time.monotonic() + self.RETRY
            return self._saved

    # Drebedengi exposes tools only, so don't waste requests on the rest
    async def _list_prompts(self):
        return []

    async def _list_resources(self):
        return []

    async def _list_resource_templates(self):
        return []


def create_transport(url: str, token: str):
    return StreamableHttpTransport(
        url=url,
        headers={"authorization": f"Bearer {token}"},  # keep lowercase
    )


def create_app():
    dd_url = os.environ["DD_URL"]
    dd_token = os.environ["DD_TOKEN"]

    dd_provider = StickyProxyProvider(
        lambda: ProxyClient(create_transport(dd_url, dd_token))
    )

    lookup_server = create_proxy(
        Client(
            create_transport(os.environ["LOOKUP_URL"], os.environ["LOOKUP_TOKEN"]),
            name="product-lookup",
        ),
        name="product-lookup",
    )

    gateway = FastMCP(name="gateway")
    gateway.add_provider(dd_provider, namespace="dd")
    gateway.mount(lookup_server, namespace="lookup")

    return gateway.http_app(
        path="/mcp",
        stateless_http=False,
    )


class BearerAuth:
    # Only these request headers reach the app (and possibly the backends)
    KEEP = {
        b"host", b"content-type", b"content-length", b"accept",
        b"mcp-session-id", b"mcp-protocol-version", b"last-event-id",
    }

    def __init__(self, app):
        self.app = app
        self.expected = f"Bearer {TOKEN}".encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            got = dict(scope["headers"]).get(b"authorization", b"")

            if not hmac.compare_digest(got, self.expected):
                await send({
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [(b"content-length", b"0")],
                })
                await send({
                    "type": "http.response.body",
                    "body": b"",
                })
                return

            scope = dict(scope, headers=[
                (k, v) for k, v in scope["headers"] if k in self.KEEP
            ])

        await self.app(scope, receive, send)


app = BearerAuth(create_app())


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=int(os.getenv("GATEWAY_PORT", "8001")),
        access_log=False,
    )