"""Endpoint-specific USD rate cards from the public AI/ML API model catalog."""

from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Rate, RateOverride
from .aimlapi_schedules import Change, scheduled_change
from .documents.tables import tier
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing
from .references import Object, document, record, rows, text

URL = "https://api.aimlapi.com/v1/models?include=pricing,modalities"
CHAT = "openai/chat-completions"
EMBED = "openai/embeddings"
PROVIDER = "aimlapi"
NAME = "AI/ML API"
# "measure" is "output" even for user-supplied prompt tokens. The exact
# origin, phase and author identify the component.
COMPONENTS = {
    ("provided", "inference", "user"): "input",
    ("cached", "inference", "user"): "read",
    ("generated", "inference", "model"): "output",
    ("generated", "reasoning", "model"): "reasoning",
}


def token_amounts(units: list[Object], embedding: bool) -> dict[str, Decimal]:
    result: dict[str, Decimal] = {}
    for unit in units:
        key = (text(unit["origin"]), text(unit["phase"]), text(unit["author"]))
        component = COMPONENTS.get(key)
        per = unit["per"]
        if (
            component is None
            or component in result
            or unit["type"] != "charge"
            or unit["measure"] != "output"
            or unit["name"] != "token"
            or unit["variable"] is not False
            or type(per) is not int
            or per not in (1, 1000, MILLION)
        ):
            raise ValueError("Invalid or duplicate AI/ML API token charge")
        result[component] = decimal(unit["price"]) * (MILLION // per)
    if embedding:
        if result.keys() != {"input"}:
            raise ValueError("Expected a single AI/ML API embedding charge")
    elif not {"input", "output"} <= result.keys():
        raise ValueError("Incomplete AI/ML API token pair")
    return result


def supported(units: list[Object]) -> bool:
    return all(
        u["content"] == "text" and u["origin"] not in ("cache_write", "cache_write_1h")
        for u in units
    )


def token_rates(
    pricing: Object, embedding: bool, change: Change | None = None
) -> list[Rate]:
    units = rows(pricing["units"])
    if change and (not supported(units) or not supported(change.units)):
        raise ValueError("Incompatible AI/ML API scheduled units")
    if not supported(units):
        return []
    base = token_amounts(units, embedding)
    if not change and "batch" in pricing:
        spec = record(pricing["batch"])
        other = rows(spec["units"])
        if spec["thresholds"] or not supported(other):
            return []
        change = Change(tier("batch"), other)
    override = token_amounts(change.units, embedding) if change else None
    result = []
    for direction in ("input", "output"):
        if direction not in base:
            continue
        incoming = direction == "input"
        rate = Rate(
            modality="text",
            direction=direction,
            quantity=MILLION,
            price=base[direction],
            cache=CacheCost(read=base["read"]) if incoming and "read" in base else None,
            reasoning=None if incoming else base.get("reasoning"),
        )
        if change and override:
            rate.overrides.append(
                RateOverride(
                    when=change.when,
                    price=override[direction],
                    replace_cache=incoming,
                    cache=(
                        CacheCost(read=override["read"])
                        if incoming and "read" in override
                        else None
                    ),
                    replace_reasoning=not incoming,
                    reasoning=None if incoming else override.get("reasoning"),
                )
            )
        result.append(rate)
    return result


def limit(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value <= 0:
        raise ValueError("Invalid AI/ML API token limit")
    return value


def modes(value: object) -> list[str]:
    if not isinstance(value, list):
        raise TypeError("Expected AI/ML API modalities")
    return [text(mode) for mode in value]


def rates(pricing: Object, embedding: bool) -> list[Rate]:
    # Provider-reported bills only publish fallback estimates. A fixed
    # table can still have thresholds or separate tool charges.
    if pricing["kind"] in ("variable", "variants"):
        return []
    if (
        pricing["kind"] != "fixed"
        or pricing["currency"] != "USD"
        or pricing["variable"] is not False
    ):
        raise ValueError("Unexpected AI/ML API pricing")
    if (
        pricing["thresholds"]
        or pricing["dimensions"]
        or pricing["variants"]
        or "billing" in pricing
        or "schedule" in pricing
    ):
        return []
    return token_rates(pricing, embedding)


def provider_reported(pricing: Object) -> bool:
    if pricing["kind"] != "variable" or "billing" not in pricing:
        return False
    if (
        pricing["variable"] is not True
        or pricing["currency"] != "USD"
        or pricing["billing"]
        != {"source": "provider-reported", "fallback": "listed-token-estimate"}
    ):
        raise ValueError("Unknown AI/ML API variable billing policy")
    return True


def model(row: Object, prices: list[Rate], embedding: bool) -> Offering:
    info = record(row["info"])
    modalities = record(row["modalities"])
    return listing(
        PROVIDER,
        NAME,
        URL,
        text(row["id"]),
        prices,
        name=text(info["name"]),
        kind="embedding" if embedding else "chat",
        context=limit(info.get("contextLength")),
        output_limit=limit(info.get("outputMax")),
        inputs=modes(modalities["input"]),
        outputs=modes(modalities["output"]),
        summary=(
            None
            if embedding or not prices
            else "These rates apply to the Chat Completions endpoint."
        ),
    )


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    if payload["object"] != "list" or payload.keys() != {"object", "data"}:
        raise ValueError("Expected a complete AI/ML API catalog")
    result = []
    for row in rows(payload["data"]):
        if row["type"] not in (CHAT, EMBED):
            continue
        embedding = row["type"] == EMBED
        pricing = record(row["pricing"])
        if not embedding and provider_reported(pricing):
            # A listed estimate is not the charge. This evidence also prevents
            # a directory fallback from supplying a fixed quote for this ID.
            item = model(row, [], False)
            item.pricing_status = "variable"
            item.variable_reason = "provider_reported"
            item.price_source = URL
            result.append(item)
        elif not embedding and pricing["kind"] == "variable" and "schedule" in pricing:
            if change := scheduled_change(pricing):
                item = model(row, token_rates(pricing, False, change), False)
                assert item.tariff
                item.tariff.effective_from = change.start
                item.tariff.effective_until = change.end
                result.append(item)
        elif prices := rates(pricing, embedding):
            result.append(model(row, prices, embedding))
    return result


feed = ProviderFeed(PROVIDER, "AI ML API prices", URL, parse, revision=3)
