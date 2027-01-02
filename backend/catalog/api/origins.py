"""Allow the catalog UI to read FastAPI directly on a trusted LAN or public site."""

import os
from ipaddress import IPv4Address
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

DEV_DOCS_PORT = 3100


def dev_site_port() -> int:
    return int(os.getenv("CATALOG_DEV_SITE_PORT", "3000"))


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
    # Only RFC 1918. IPv4Address.is_private also accepts reserved ranges.
    first, second = ip.packed[:2]
    if (
        first == 10
        or (first == 172 and 16 <= second <= 31)
        or (first, second) == (192, 168)
    ):
        return address
    return None


def docs_origin(configured: str) -> str | None:
    """Browsers send the origin without the documentation mount path."""
    try:
        docs = urlsplit(configured)
        port = docs.port
    except ValueError:
        return None
    hostname = docs.hostname
    defaults = {"http": 80, "https": 443}
    if (
        docs.scheme not in defaults
        or not hostname
        or docs.username is not None
        or docs.query
        or docs.fragment
    ):
        return None
    host = f"[{hostname}]" if ":" in hostname else hostname
    if port is not None and port != defaults[docs.scheme]:
        host = f"{host}:{port}"
    return f"{docs.scheme}://{host}"


def local_origin_matches(
    origin: str, scheme: str, host: str, address: str, *, allow_docs: bool
) -> bool:
    # Origin must contain only a scheme and an exact authority. Do not normalize
    # away credentials, a path or a trailing query/fragment delimiter.
    protocol, separator, authority = origin.partition("://")
    if not separator or protocol != scheme or scheme not in {"http", "https"}:
        return False
    if authority in {host, f"{address}:{dev_site_port()}"}:
        return True
    return allow_docs and authority == f"{address}:{DEV_DOCS_PORT}"


def allowed_request(headers: Headers, *, scheme: str, docs_read: bool = False) -> bool:
    hosts = headers.getlist("host")
    origins = headers.getlist("origin")
    if len(hosts) != 1 or len(origins) > 1:
        return False
    host = hosts[0].lower()
    local = local_address(host)
    api = urlsplit(os.getenv("CATALOG_API", "")).netloc.lower()
    if not host or (not local and host != api):
        return False
    if not origins:
        return True  # Native MCP clients can omit Origin.
    origin = origins[0].lower()
    configured = os.getenv("CATALOG_DOCS_URL")
    if docs_read and configured and origin == docs_origin(configured):
        return True
    if public := os.getenv("CATALOG_SITE_URL"):
        return origin == public.rstrip("/").lower()
    if not local:
        return False
    return local_origin_matches(
        origin, scheme, host, local, allow_docs=docs_read and not configured
    )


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
        docs_read = scope["path"].startswith("/v1/") and scope["method"] in {
            "GET",
            "HEAD",
            "OPTIONS",
        }
        if not allowed_request(headers, scheme=scope["scheme"], docs_read=docs_read):
            await Response("Invalid Host or Origin", status_code=403)(
                scope, receive, send
            )
            return
        cors = CORSMiddleware(
            self.app,
            allow_origins=headers.getlist("origin"),
            allow_methods=["GET", "HEAD"] if docs_read else ["GET", "HEAD", "POST"],
            allow_headers=[
                "If-None-Match",
                "MCP-Protocol-Version",
                "Mcp-Session-Id",
                "Last-Event-ID",
            ],
            expose_headers=["ETag", "Mcp-Session-Id", "X-Request-ID", "Retry-After"],
        )
        await cors(scope, receive, send)
