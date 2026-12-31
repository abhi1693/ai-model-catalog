"""Translate a Models.dev provider file into normalized offerings."""

import re
from typing import Any

from ...schemas.catalog import Details, Offering, ProviderInfo, Status
from ...schemas.pricing import Tariff
from ...services.tariffs import token_prices
from .endpoints import ALIASES, CATALOG, PLANS
from .pricing import rich_rates
from .schemas import ProviderBlock


def modalities(values: list[str]) -> list[str]:
    def category(value: str) -> str:
        if value == "application/pdf":
            return "pdf"
        if value.startswith(("image/", "video/", "audio/", "text/")):
            return value.split("/")[0]
        return value

    return list(dict.fromkeys(category(value) for value in values))


def offering(info: ProviderInfo, model: dict[str, Any]) -> Offering:
    caps = model["capabilities"]
    reason = caps["reasoning"]
    params = {
        k: caps[k]
        for k in ("temperature", "top_p", "top_k", "store", "prompt_cache_key")
        if k in caps
    }
    flags = {
        k: caps[k]
        for k in ("batch", "stream_usage", "system_updates", "effort_updates")
        if k in caps
    }
    limits = model["limit"]
    modes = model["modalities"]
    inputs = modalities(modes["input"])
    outputs = modalities(modes["output"])
    flags.update(
        tools=caps["tools"]["supported"],
        reasoning=reason["supported"],
        vision="image" in inputs,
        attachment=any(v != "text" for v in inputs),
    )
    if "structured_output" in caps:
        flags["structured_outputs"] = caps["structured_output"]
    if "cache" in caps:
        flags["cache"] = bool(caps["cache"])
    if model["recommended_api"] not in model["api"]:
        raise ValueError("Unknown recommended API")
    phase = model.get("status")
    status: Status = (
        "preview"
        if phase in {"alpha", "beta"}
        else "deprecated"
        if phase == "deprecated"
        else "listed"
    )
    # Subscription credits and zero placeholders are not a per-token API tariff.
    plan = info.id in PLANS
    cost = {} if plan else model.get("cost", {})
    rates = rich_rates(cost)
    details = Details(
        description=model["description"],
        knowledge=model.get("knowledge"),
        release_date=model.get("release_date"),
        last_updated=model.get("last_updated"),
        phase=phase,
        input_formats=modes["input"],
        output_formats=modes["output"],
        request_bytes=limits.get("request_bytes"),
        file_limits={k: limits[k] for k in ("image", "pdf") if k in limits},
        service_tiers=caps.get("service_tier", []),
        cache=caps.get("cache"),
        reasoning=reason,
        protocols=model["api"],
        recommended_api=model["recommended_api"],
        modes=model.get("experimental", {}).get("modes", {}),
    )
    return Offering(
        provider=info.id,
        provider_name=info.name,
        upstream_id=model["id"],
        canonical_id=model.get("canonical_id"),
        name=model["name"],
        model_type=model["type"],
        family=model.get("family"),
        status=status,
        details=details,
        access="oauth_plan" if plan else "api",
        capabilities=flags,
        parameters=params,
        reasoning_efforts=reason.get("effort", []),
        context=limits.get("context") or None,
        input_limit=limits.get("input") or None,
        output_limit=limits.get("output") or None,
        inputs=inputs,
        outputs=outputs,
        open_weights=model.get("open_weights"),
        tariff=Tariff(rates=rates, multipliers=cost.get("multipliers", []))
        if rates
        else None,
        prices=token_prices(rates),
        has_rates=bool(rates),
        source=CATALOG,
        price_source=CATALOG if rates else None,
    )


def provider_id(key: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", key):
        raise ValueError("Invalid provider ID")
    return ALIASES.get(key, key)


def block(key: str, provider: dict[str, Any]) -> ProviderBlock:
    if key != provider["id"]:
        raise ValueError("Provider ID mismatch")
    info = ProviderInfo(
        id=provider_id(key),
        name=provider["name"],
        doc=provider["doc"],
        env=provider["env"],
        source_id=key,
    )
    models = []
    for name, model in sorted(provider["models"].items()):
        if name != model["id"]:
            raise ValueError("Model ID mismatch")
        if any(p in {"", ".", ".."} for p in name.split("/")):
            raise ValueError("Invalid model ID")
        models.append(offering(info, model))
    if not models:
        raise ValueError("Empty provider")
    return ProviderBlock(info=info, models=models)
