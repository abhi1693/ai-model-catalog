"""Translate native pricing rules and derive complete text token tables."""

from decimal import Decimal
from typing import Any

from ...schemas.pricing import ContextRate, Prices, Rate, RateOverride


def rich_rates(cost: dict[str, Any]) -> list[Rate]:
    rates = []
    for modality in ("text", "image", "audio", "video"):
        for direction, info in cost.get(modality, {}).items():
            quantity = (
                1_000_000 if info.get("unit", "token") in ("token", "character") else 1
            )
            rates.append(
                Rate.model_validate(
                    {
                        "modality": modality,
                        "direction": direction,
                        "quantity": quantity,
                        **info,
                    }
                )
            )
    if web := cost.get("web_search"):
        rates.append(
            Rate(
                unit="search",
                quantity=1000,
                modality="web_search",
                direction="request",
                **web,
            )
        )
    return rates


def token_prices(rates: list[Rate]) -> Prices | None:
    """Project comparable text rates. Preserve conditional rules separately for quotes."""
    base: dict[str, Decimal] = {}
    tiers: dict[int, dict[str, Decimal]] = {}
    for rate in rates:
        if rate.modality != "text" or rate.unit != "token":
            continue
        prices: list[Rate | RateOverride] = [rate, *rate.overrides]
        for item in prices:
            target = base
            if not isinstance(item, Rate):
                match item.when:
                    case {"context": {"gt": int(threshold), **extra}, **rest} if (
                        not extra and not rest and threshold > 0
                    ):
                        target = tiers.setdefault(threshold, {})
                    case _:
                        continue
            if item.price is not None:
                target[rate.direction] = item.price
            if item.reasoning is not None:
                target["reasoning"] = item.reasoning
            if item.cache:
                if item.cache.read is not None:
                    target["cache_read"] = item.cache.read
                if isinstance(item.cache.write, Decimal):
                    target["cache_write"] = item.cache.write
    if not {"input", "output"} <= base.keys():
        return None
    current = base.copy()
    rows = []
    for threshold, override in sorted(tiers.items()):
        current.update(override)
        rows.append(ContextRate.model_validate({**current, "above_tokens": threshold}))
    return Prices.model_validate({**base, "tiers": rows})
