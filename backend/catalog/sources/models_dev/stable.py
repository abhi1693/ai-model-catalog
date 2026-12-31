"""Stable directory fallback when there is no verified detailed baseline."""

from decimal import Decimal
from typing import Literal, NotRequired, Required, TypedDict

from ...schemas.catalog import Offering, Status
from ...schemas.pricing import (
    CacheCost,
    Direction,
    Modality,
    Rate,
    RateOverride,
    Rates,
    Tariff,
)
from ...services.tariffs import token_prices
from ..listings import decimal
from .endpoints import STABLE
from .parser import provider_id

type Amount = int | str | Decimal
type PriceKey = Literal["input", "output", "input_audio", "output_audio"]


class TokenCosts(TypedDict, total=False):
    input: Amount
    output: Amount
    input_audio: Amount
    output_audio: Amount
    cache_read: Amount
    cache_write: Amount
    reasoning: Amount


class Threshold(TypedDict):
    type: str
    size: int


class Band(TokenCosts):
    tier: Threshold


class Cost(TokenCosts, total=False):
    tiers: list[Band]
    context_over_200k: TokenCosts


class ReasoningOption(TypedDict):
    type: str
    values: list[str]


class Model(TypedDict, total=False):
    id: Required[str]
    name: Required[str]
    limit: dict[str, int]
    modalities: dict[str, list[str]]
    canonical_model_id: str
    status: str
    reasoning_options: list[ReasoningOption]
    open_weights: bool
    temperature: bool
    tool_call: bool
    reasoning: bool
    structured_output: bool
    attachment: bool
    cost: Cost


type Capability = Literal["tool_call", "reasoning", "structured_output", "attachment"]
CAPABILITIES: dict[Capability, str] = {
    "tool_call": "tools",
    "reasoning": "reasoning",
    "structured_output": "structured_outputs",
    "attachment": "attachment",
}


class Provider(TypedDict):
    id: NotRequired[str]
    name: str
    models: dict[str, Model]


def token_rates(cost: Cost) -> list[Rate]:
    """Only project complete, strictly increasing context bands."""
    keys = set(cost) - {"tiers", "context_over_200k"}
    if not {"input", "output"} <= keys or keys - Rates.model_fields.keys() - {
        "input_audio",
        "output_audio",
    }:
        return []
    if "context_over_200k" in cost and not cost.get("tiers"):
        return []
    tiers = cost.get("tiers", [])
    previous = 0
    for row in tiers:
        tier = row["tier"]
        size = tier["size"]
        if (
            tier["type"] != "context"
            or row.keys() != keys | {"tier"}
            or type(size) is not int
            or size <= previous
        ):
            return []
        previous = size

    rates: list[Rate] = []

    def reasoning(row: TokenCosts) -> Decimal | None:
        value = row.get("reasoning")
        return decimal(value) if value is not None else None

    def add(modality: Modality, direction: Direction, key: PriceKey) -> None:
        if key not in keys:
            return
        incoming = key == "input"

        def cache(row: TokenCosts) -> CacheCost | None:
            return (
                CacheCost.model_validate(
                    {"read": row.get("cache_read"), "write": row.get("cache_write")}
                )
                if incoming
                else None
            )

        rates.append(
            Rate(
                modality=modality,
                direction=direction,
                quantity=1_000_000,
                price=decimal(cost[key]),
                cache=cache(cost),
                reasoning=reasoning(cost) if key == "output" else None,
                overrides=[
                    RateOverride(
                        when={"context": {"gt": row["tier"]["size"]}},
                        price=decimal(row[key]),
                        replace_cache=incoming,
                        cache=cache(row),
                        reasoning=reasoning(row) if key == "output" else None,
                    )
                    for row in tiers
                ],
            )
        )

    add("text", "input", "input")
    add("text", "output", "output")
    add("audio", "input", "input_audio")
    add("audio", "output", "output_audio")
    return rates


def parse(
    data: dict[str, Provider], *, excluded: frozenset[str] = frozenset()
) -> list[Offering]:
    result = []
    for provider, group in data.items():
        key = provider_id(provider)
        if key in excluded:
            continue
        if group.get("id", provider) != provider:
            raise ValueError("Provider ID mismatch")
        for upstream_id, item in group["models"].items():
            if upstream_id != item["id"]:
                raise ValueError("Model ID mismatch")
            limits = item.get("limit", {})
            modalities = item.get("modalities", {})
            inputs, outputs = modalities.get("input", []), modalities.get("output", [])
            caps = {
                dest: item[src] for src, dest in CAPABILITIES.items() if src in item
            }
            if inputs:
                caps["vision"] = "image" in inputs
            params = (
                {"temperature": item["temperature"]} if "temperature" in item else {}
            )
            efforts: list[str] = next(
                (
                    entry["values"]
                    for entry in item.get("reasoning_options", [])
                    if entry["type"] == "effort"
                ),
                [],
            )
            status: Status = "active"
            if item.get("status") == "deprecated":
                status = "deprecated"
            elif item.get("status") in ("alpha", "beta"):
                status = "preview"
            rates = token_rates(item.get("cost", Cost())) if "text" in outputs else []
            result.append(
                Offering(
                    provider=key,
                    provider_name=group["name"],
                    upstream_id=item["id"],
                    name=item["name"],
                    canonical_id=item.get("canonical_model_id"),
                    status=status,
                    inputs=inputs,
                    outputs=outputs,
                    capabilities=caps,
                    parameters=params,
                    reasoning_efforts=efforts,
                    open_weights=item.get("open_weights"),
                    context=limits.get("context") or None,
                    output_limit=limits.get("output") or None,
                    prices=token_prices(rates),
                    tariff=Tariff(rates=rates) if rates else None,
                    has_rates=bool(rates),
                    source=STABLE,
                    price_source=STABLE if rates else None,
                )
            )
    return result
