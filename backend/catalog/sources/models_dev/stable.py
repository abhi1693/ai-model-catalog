"""Stable directory fallback when there is no verified detailed baseline."""

from typing import Any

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
from .endpoints import STABLE
from .parser import provider_id


def token_rates(cost: dict[str, Any]) -> list[Rate]:
    """Only project complete, strictly increasing context bands."""
    keys = cost.keys() - {"tiers", "context_over_200k"}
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

    def add(modality: Modality, direction: Direction, key: str) -> None:
        if key not in keys:
            return
        incoming = key == "input"

        def cache(row: dict[str, Any]) -> CacheCost | None:
            return (
                CacheCost(read=row.get("cache_read"), write=row.get("cache_write"))
                if incoming
                else None
            )

        rates.append(
            Rate(
                modality=modality,
                direction=direction,
                quantity=1_000_000,
                price=cost[key],
                cache=cache(cost),
                reasoning=cost.get("reasoning") if key == "output" else None,
                overrides=[
                    RateOverride(
                        when={"context": {"gt": row["tier"]["size"]}},
                        price=row[key],
                        replace_cache=incoming,
                        cache=cache(row),
                        reasoning=row.get("reasoning") if key == "output" else None,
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
    data: dict[str, Any], *, excluded: frozenset[str] = frozenset()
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
                dest: item[src]
                for src, dest in (
                    ("tool_call", "tools"),
                    ("reasoning", "reasoning"),
                    ("structured_output", "structured_outputs"),
                    ("attachment", "attachment"),
                )
                if src in item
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
            status: Status = "listed"
            if item.get("status") == "deprecated":
                status = "deprecated"
            elif item.get("status") in ("alpha", "beta"):
                status = "preview"
            rates = token_rates(item.get("cost", {})) if "text" in outputs else []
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
