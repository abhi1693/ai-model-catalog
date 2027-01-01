"""Resolve the rate limit identity only from a trusted network hop."""

import os
import re
from hashlib import sha256
from ipaddress import (
    IPv4Address,
    IPv4Network,
    IPv6Address,
    IPv6Network,
    ip_address,
    ip_network,
)
from typing import NamedTuple

from starlette.datastructures import Headers
from starlette.types import Scope

type Address = IPv4Address | IPv6Address
type Proxies = tuple[IPv4Network | IPv6Network, ...]

PSEUDO_IPV4 = IPv4Network("240.0.0.0/4")


class Client(NamedTuple):
    key: str
    country: str | None


def cloudflare_proxies() -> Proxies:
    setting = os.getenv("CATALOG_CF_TRUSTED_PROXIES", "").strip()
    if not setting:
        return ()
    try:
        proxies = tuple(ip_network(item.strip()) for item in setting.split(","))
        if all(network.prefixlen for network in proxies):
            return proxies
    except ValueError:
        pass
    raise ValueError("CATALOG_CF_TRUSTED_PROXIES requires specific IPs or CIDRs")


def parse_address(value: str) -> Address | None:
    if "%" in value:
        return None
    try:
        address = ip_address(value)
    except ValueError:
        return None
    if isinstance(address, IPv6Address):
        return address.ipv4_mapped or address
    return address


def single_ip(headers: Headers, name: str) -> Address | None:
    values = headers.getlist(name)
    return parse_address(values[0]) if len(values) == 1 else None


def cloudflare_address(headers: Headers) -> Address | None:
    address = single_ip(headers, "cf-connecting-ip")
    # In Overwrite Headers mode the primary value is a Class E pseudo IPv4.
    # Never let a supplementary header override a regular visitor address.
    if isinstance(address, IPv4Address) and address in PSEUDO_IPV4:
        original = single_ip(headers, "cf-connecting-ipv6")
        if isinstance(original, IPv6Address):
            return original
    return address


def request_client(scope: Scope) -> Client:
    # Reuse the same verified identity for access logs and admission control.
    cached = scope.get("catalog.client")
    if isinstance(cached, Client):
        return cached
    peer = scope.get("client")
    address = parse_address(peer[0]) if peer else None
    if address is None:
        return Client("unknown", None)
    country = None
    proxies: Proxies = getattr(scope["app"].state, "cloudflare_proxies", ())
    if any(address in network for network in proxies):
        headers = Headers(scope=scope)
        address = cloudflare_address(headers) or address
        codes = headers.getlist("cf-ipcountry")
        if len(codes) == 1 and re.fullmatch(r"[A-Z]{2}|T1", codes[0]):
            country = codes[0]
    # One IPv4 address or IPv6 /64, independent of port or privacy address.
    client = Client(sha256(address.packed[:8]).hexdigest(), country)
    scope["catalog.client"] = client
    return client
