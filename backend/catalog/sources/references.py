"""Shared validation for exact, comparable USD base charges."""

import json
from collections.abc import Iterable
from decimal import Decimal

from ..schemas.pricing import Rates
from ..schemas.snapshots import ReferencePrice
from .listings import decimal

type Object = dict[str, object]


def unique(pairs: list[tuple[str, object]]) -> Object:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate reference key")
    return result


def text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TypeError("Expected nonempty reference text")
    return value


def record(value: object) -> Object:
    if not isinstance(value, dict):
        raise TypeError("Expected an object")
    return value


def rows(value: object) -> list[Object]:
    if not isinstance(value, list):
        raise TypeError("Expected reference records")
    return [record(row) for row in value]


def document(body: bytes) -> Object:
    return record(json.loads(body, parse_float=Decimal, object_pairs_hook=unique))


def pair(incoming: object, outgoing: object, cached: object, scale: int = 1) -> Rates:
    return Rates(
        input=decimal(incoming) * scale,
        output=decimal(outgoing) * scale,
        cache_read=decimal(cached) * scale if cached is not None else None,
    )


def references(entries: Iterable[tuple[str, object, Rates]]) -> list[ReferencePrice]:
    """Conflicting duplicates cannot be resolved by source ordering."""
    prices: dict[tuple[str, str], Rates] = {}
    ambiguous = set()
    for provider, key, rates in entries:
        if (
            not isinstance(key, str)
            or key.strip() != key
            or any(part in {"", ".", ".."} for part in key.split("/"))
        ):
            continue
        if rates.input == rates.output == 0 and not (
            provider == "openrouter" and key.endswith(":free")
        ):
            continue
        identity = provider, key
        if prices.setdefault(identity, rates) != rates:
            ambiguous.add(identity)
    return [
        ReferencePrice(provider=provider, upstream_id=key, rates=rates)
        for (provider, key), rates in prices.items()
        if (provider, key) not in ambiguous
    ]
