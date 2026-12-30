"""Allow the catalog UI to read FastAPI directly on a trusted LAN or public site."""

import os
from ipaddress import IPv4Address, IPv4Network
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

PRIVATE_NETWORKS = tuple(
    IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
DEV_SITE_PORT = 3000


def local_address(host: str) -> str | None:
    address, colon, port = host.partition(":")
    if colon and not (
        1 <= len(port) <= 5
        and port.isascii()
        and port.isdigit()
        and not port.startswith("0")
        and int(port) <= 65535
    ):
        return None
    if address in {"localhost", "127.0.0.1"}:
        return address
    try:
        ip = IPv4Address(address)
    except ValueError:
        return None
    return address if any(ip in network for network in PRIVATE_NETWORKS) else None


def allowed_request(headers: Headers) -> bool:
    hosts = headers.getlist("host")
    origins = headers.getlist("origin")
    if len(hosts) != 1 or len(origins) > 1:
        return False
    host = hosts[0].lower()
    local = local_address(host)
    if not local and host != urlsplit(os.getenv("CATALOG_API", "")).netloc.lower():
        return False
    if not host:
        return False
    if not origins:
        return True  # Native MCP clients can omit Origin.
    origin = origins[0].lower()
    if public := os.getenv("CATALOG_SITE_URL"):
        return origin == public.rstrip("/").lower()
    return bool(local) and origin in {
        f"http://{host}",
        f"http://{local}:{DEV_SITE_PORT}",
    }


class BrowserAccess:
    """Validate the address pair before allowing cross-origin reads or MCP calls."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if "origin" not in headers and scope["path"].rstrip("/") != "/mcp":
            await self.app(scope, receive, send)
            return
        if not allowed_request(headers):
            await Response("Invalid Host or Origin", status_code=403)(
                scope, receive, send
            )
            return
        cors = CORSMiddleware(
            self.app,
            allow_origins=headers.getlist("origin"),
            allow_methods=["GET", "HEAD", "POST"],
            allow_headers=[
                "If-None-Match",
                "MCP-Protocol-Version",
                "Mcp-Session-Id",
                "Last-Event-ID",
            ],
            expose_headers=["ETag", "Mcp-Session-Id"],
        )
        await cors(scope, receive, send)
