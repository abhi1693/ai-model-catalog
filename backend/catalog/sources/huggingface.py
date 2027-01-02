"""Prices belong to a particular live route on the Hugging Face router."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import NotRequired, TypedDict

from ..schemas.catalog import Offering, Route
from ..schemas.pricing import CacheCost, Tariff
from .feeds import ModelList, ProviderFeed, json_models
from .listings import decimal, listing, tokens

URL = "https://router.huggingface.co/v1/models"


class InferenceProvider(TypedDict):
    status: str
    provider: str
    pricing: NotRequired[dict[str, Decimal] | None]
    context_length: NotRequired[int | None]
    max_completion_tokens: NotRequired[int | None]


class Model(TypedDict):
    id: str
    providers: list[InferenceProvider]
    architecture: dict[str, list[str]]


def parse(data: ModelList[Model]) -> list[Offering]:
    result = []
    for item in data["data"]:
        routes = []
        for row in item["providers"]:
            if row["status"] != "live":
                continue
            price = row.get("pricing") or {}
            tariff = None
            if "input" in price and "output" in price:
                tariff = Tariff(
                    rates=tokens(
                        decimal(price["input"]),
                        decimal(price["output"]),
                        CacheCost(
                            read=price.get("input_cache_read"),
                            write=price.get("input_cache_write"),
                        ),
                    )
                )
            routes.append(
                Route(
                    id=row["provider"],
                    context=row.get("context_length") or None,
                    output_limit=row.get("max_completion_tokens") or None,
                    tariff=tariff,
                    source=URL,
                )
            )
        # Keep an explicitly offline listing unpriced. Omitting it would
        # restore the last live route or let a directory advertise a quote.
        if item["providers"]:
            arch = item["architecture"]
            result.append(
                listing(
                    "huggingface",
                    "Hugging Face",
                    URL,
                    item["id"],
                    [],
                    routes=routes,
                    summary=None if routes else "The router reports no live provider.",
                    inputs=arch["input_modalities"],
                    outputs=arch["output_modalities"],
                )
            )
    return result


def now() -> datetime:
    return datetime.now(UTC)


def cutoff() -> datetime:
    hours = int(os.getenv("CATALOG_HF_PRICE_GRACE_HOURS", "24"))
    return now() - timedelta(hours=max(0, hours))


feed = ProviderFeed(
    retention_cutoff=cutoff,
    revision=2,
    provider="huggingface",
    name="Hugging Face",
    url=URL,
    parse=json_models(parse),
    allow_directory_prices=False,
)
