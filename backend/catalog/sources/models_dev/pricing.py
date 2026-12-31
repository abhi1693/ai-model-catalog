"""Translate native pricing rules and derive complete text token tables."""

from typing import Any

from ...schemas.pricing import Rate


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
