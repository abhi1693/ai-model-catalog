"""Stable directory fallback when there is no verified detailed baseline."""

from typing import Any

from ...schemas.catalog import Offering, Status
from ...schemas.pricing import ContextRate, Prices, Rates
from .endpoints import STABLE
from .parser import provider_id


def token_rates(cost: dict[str, Any]) -> dict[str, Any]:
    return {key: cost[key] for key in Rates.model_fields if key in cost}


def model_prices(cost: dict[str, Any]) -> Prices | None:
    if "input" not in cost or "output" not in cost:
        return None
    if cost.keys() - Rates.model_fields.keys() - {"tiers", "context_over_200k"}:
        return None
    if "context_over_200k" in cost and not cost.get("tiers"):
        return None
    tiers = []
    for tier in cost.get("tiers", []):
        if tier["tier"]["type"] != "context" or tier.keys() != token_rates(
            cost
        ).keys() | {"tier"}:
            return None
        tiers.append(
            ContextRate(above_tokens=tier["tier"]["size"], **token_rates(tier))
        )
    return Prices(**token_rates(cost), tiers=tiers)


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
            rates = model_prices(item.get("cost", {})) if "text" in outputs else None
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
                    prices=rates,
                    source=STABLE,
                    price_source=STABLE if rates else None,
                )
            )
    return result
