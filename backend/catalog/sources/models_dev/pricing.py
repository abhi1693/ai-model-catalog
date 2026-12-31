"""Translate native pricing rules and derive complete text token tables."""

from typing import TypedDict

from ...schemas.pricing import Rate

type RateTable = dict[str, dict[str, object]]


class RichCost(TypedDict, total=False):
    text: RateTable
    image: RateTable
    audio: RateTable
    video: RateTable
    web_search: dict[str, object]
    multipliers: list[dict[str, object]]


def rich_rates(cost: RichCost) -> list[Rate]:
    rates = []
    for modality, table in (
        ("text", cost.get("text", {})),
        ("image", cost.get("image", {})),
        ("audio", cost.get("audio", {})),
        ("video", cost.get("video", {})),
    ):
        for direction, info in table.items():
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
            Rate.model_validate(
                {
                    **web,
                    "unit": "search",
                    "quantity": 1000,
                    "modality": "web_search",
                    "direction": "request",
                }
            )
        )
    return rates
