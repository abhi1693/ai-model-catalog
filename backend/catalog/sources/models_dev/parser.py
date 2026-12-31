"""Translate a Models.dev provider file into normalized offerings."""

import re
from typing import NotRequired, Required, TypedDict

from ...schemas.catalog import Details, Offering, Protocol, ProviderInfo, Status
from ...schemas.pricing import Multiplier, Tariff
from ...services.tariffs import token_prices
from .endpoints import ALIASES, CATALOG, PLANS
from .pricing import RichCost, rich_rates
from .schemas import ProviderBlock


class Support(TypedDict):
    supported: bool


class Reasoning(Support):
    toggle: NotRequired[bool]
    effort: NotRequired[list[str]]


class Capabilities(TypedDict, total=False):
    reasoning: Required[Reasoning]
    tools: Required[Support]
    temperature: bool
    top_p: bool
    top_k: bool
    store: bool
    prompt_cache_key: bool
    batch: bool
    stream_usage: bool
    system_updates: bool
    effort_updates: bool
    structured_output: bool
    cache: bool | dict[str, object]
    service_tier: list[str]


class Limits(TypedDict, total=False):
    context: int
    input: int
    output: int
    request_bytes: int
    image: dict[str, int]
    pdf: dict[str, int]


class ProtocolData(TypedDict):
    base_url: str
    sdk: dict[str, str]
    path: NotRequired[str | None]
    capabilities: NotRequired[dict[str, object]]
    compatibility: NotRequired[dict[str, object]]


class ModelOptions(TypedDict, total=False):
    status: str
    cost: RichCost
    knowledge: str
    release_date: str
    last_updated: str
    canonical_id: str
    family: str
    open_weights: bool
    experimental: dict[str, dict[str, dict[str, object]]]


class ModelData(ModelOptions):
    id: str
    name: str
    type: str
    description: str
    capabilities: Capabilities
    limit: Limits
    modalities: dict[str, list[str]]
    recommended_api: str
    api: dict[str, ProtocolData]


class ProviderData(TypedDict):
    id: str
    name: str
    env: list[str]
    doc: str
    models: dict[str, ModelData]


def modalities(values: list[str]) -> list[str]:
    def category(value: str) -> str:
        if value == "application/pdf":
            return "pdf"
        if value.startswith(("image/", "video/", "audio/", "text/")):
            return value.split("/")[0]
        return value

    return list(dict.fromkeys(category(value) for value in values))


def offering(info: ProviderInfo, model: ModelData) -> Offering:
    caps = model["capabilities"]
    reason = caps["reasoning"]
    params: dict[str, bool] = {
        k: caps[k]
        for k in ("temperature", "top_p", "top_k", "store", "prompt_cache_key")
        if k in caps
    }
    flags: dict[str, bool] = {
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
    status: Status = "preview" if phase in {"alpha", "beta"} else "active"
    if phase == "deprecated":
        status = "deprecated"
    # Subscription credits and zero placeholders are not a per-token API tariff.
    plan = info.id in PLANS
    cost = RichCost() if plan else model.get("cost", RichCost())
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
        reasoning=dict(reason),
        protocols={k: Protocol.model_validate(v) for k, v in model["api"].items()},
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
        tariff=(
            Tariff(
                rates=rates,
                multipliers=[
                    Multiplier.model_validate(item)
                    for item in cost.get("multipliers", [])
                ],
            )
            if rates
            else None
        ),
        prices=token_prices(rates),
        has_rates=bool(rates),
        source=CATALOG,
        price_source=CATALOG if rates else None,
    )


def provider_id(key: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", key):
        raise ValueError("Invalid provider ID")
    return ALIASES.get(key, key)


def block(key: str, provider: ProviderData) -> ProviderBlock:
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
