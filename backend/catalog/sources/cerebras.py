"""Cerebras public offerings and per-token prices."""

from typing import NotRequired, TypedDict

from ..schemas.catalog import Offering, Status
from ..schemas.pricing import Prices, Tariff
from .amounts import per_million
from .feeds import ModelList, ProviderFeed, json_models
from .listings import tokens

URL = "https://api.cerebras.ai/public/v1/models"


class Model(TypedDict):
    id: str
    name: str
    pricing: NotRequired[dict[str, str] | None]
    limits: NotRequired[dict[str, int]]
    capabilities: NotRequired[dict[str, bool]]
    supported_parameters: NotRequired[dict[str, bool]]
    deprecated: NotRequired[bool]
    preview: NotRequired[bool]


def parse(data: ModelList[Model]) -> list[Offering]:
    result = []
    for item in data["data"]:
        price = item.get("pricing") or {}
        rates = None
        if "prompt" in price and "completion" in price:
            rates = Prices(
                input=per_million(price["prompt"]),
                output=per_million(price["completion"]),
            )
        limits = item.get("limits", {})
        caps = item.get("capabilities", {})
        status: Status = "preview" if item.get("preview") else "active"
        if item.get("deprecated"):
            status = "deprecated"
        result.append(
            Offering(
                provider="cerebras",
                provider_name="Cerebras",
                upstream_id=item["id"],
                name=item["name"],
                status=status,
                inputs=["text", "image"] if caps.get("vision") else ["text"],
                outputs=["text"],
                capabilities=caps,
                parameters=item.get("supported_parameters", {}),
                context=limits.get("max_context_length"),
                output_limit=limits.get("max_completion_tokens"),
                prices=rates,
                tariff=(
                    Tariff(rates=tokens(rates.input, rates.output)) if rates else None
                ),
                has_rates=rates is not None,
                source=URL,
                price_source=URL if rates else None,
            )
        )
    return result


feed = ProviderFeed(
    provider="cerebras",
    name="Cerebras",
    url=URL,
    text_model_type="chat",
    parse=json_models(parse),
)
