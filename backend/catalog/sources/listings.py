"""Helpers for fixed public API listings. All amounts here are USD."""

from decimal import Decimal
from typing import TypedDict, Unpack

from ..schemas.catalog import Access, Offering, Route, Status
from ..schemas.pricing import CacheCost, Multiplier, Rate, Tariff
from ..services.tariffs import token_prices

MILLION = 1_000_000


class ListingFields(TypedDict, total=False):
    access: Access
    replacements: list[str]
    notice_source: str | None
    inputs: list[str]
    outputs: list[str]
    routes: list[Route]
    summary: str | None
    parameters: dict[str, bool]
    capabilities: dict[str, bool]
    context: int | None
    output_limit: int | None
    discount: Decimal | None
    cache_block_tokens: int | None


def decimal(value: object) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid nonnegative decimal")
    return amount


def tokens(
    incoming: Decimal, outgoing: Decimal, cache: CacheCost | None = None
) -> list[Rate]:
    return [
        Rate(
            modality="text",
            direction="input",
            quantity=MILLION,
            price=incoming,
            cache=cache,
        ),
        Rate(modality="text", direction="output", quantity=MILLION, price=outgoing),
    ]


def listing(
    provider: str,
    provider_name: str,
    url: str,
    key: str,
    rates: list[Rate],
    *,
    name: str | None = None,
    kind: str = "chat",
    status: Status = "active",
    multipliers: list[Multiplier] | None = None,
    notes: list[str] | None = None,
    **fields: Unpack[ListingFields],
) -> Offering:
    if (
        not isinstance(key, str)
        or key.strip() != key
        or any(part in {"", ".", ".."} for part in key.split("/"))
    ):
        raise ValueError("Invalid model ID")
    tariff = (
        Tariff(rates=rates, multipliers=multipliers or [], notes=notes or [])
        if rates
        else None
    )
    if kind == "chat":
        fields.setdefault("inputs", ["text"])
        fields.setdefault("outputs", ["text"])
    return Offering(
        provider=provider,
        provider_name=provider_name,
        source=url,
        price_source=url if tariff else None,
        upstream_id=key,
        name=name or key,
        model_type=kind,
        status=status,
        tariff=tariff,
        has_rates=bool(tariff),
        prices=token_prices(rates),
        **fields,
    )
