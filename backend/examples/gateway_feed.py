"""Read-only proof of AI Gateway's existing pricing parser against a catalog shard."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from urllib.parse import quote

import httpx

from catalog.schemas.catalog import Offering
from catalog.schemas.publication import Manifest, Shard


def fetch_provider(client: httpx.Client, provider: str) -> Shard:
    index = client.get("/v1/index.json").raise_for_status()
    manifest = Manifest.model_validate_json(index.content)
    entry = manifest.providers.get(provider)
    expected = "/v1/shards/" + quote(provider, safe="") + ".json"
    if not entry or entry.id != provider or entry.path != expected:
        raise ValueError("Unknown provider or unexpected shard location")
    body = client.get(expected).raise_for_status().content
    if len(body) != entry.bytes or sha256(body).hexdigest() != entry.sha256:
        raise ValueError("Provider revision changed, retry from the index")
    shard = Shard.model_validate_json(body)
    if (
        shard.provider.id != provider
        or len(shard.models) != entry.model_count
        or any(m.provider != provider for m in shard.models)
    ):
        raise ValueError("Provider payload does not match the index")
    fresh = {s.url for s in manifest.sources if not s.stale and s.checked_at}
    today = datetime.now(UTC).date()
    for model in shard.models:
        if model.source not in fresh:
            raise ValueError("Provider source is stale")
        review = model.price_review
        if review and not review.reviewed <= today < review.expires:
            raise ValueError("Price correction needs review")
        if not review and model.price_source and model.price_source not in fresh:
            raise ValueError("Pricing source is stale")
    return shard


def token_table(model: Offering) -> dict[str, object] | None:
    """Only project complete text tables without additional billing rules."""
    if (
        model.access != "api"
        or model.status in {"missing", "retired"}
        or model.model_type != "chat"
        or model.outputs != ["text"]
        or not model.prices
        or model.details
        and (model.details.rates or model.details.multipliers)
    ):
        return None
    cost = model.prices.model_dump(exclude={"tiers"}, exclude_none=True)
    cost["tiers"] = [
        {
            **tier.model_dump(exclude={"above_tokens"}, exclude_none=True),
            "tier": {"type": "context", "size": tier.above_tokens},
        }
        for tier in model.prices.tiers
    ]
    return cost


if __name__ == "__main__":
    # Run with AI Gateway's backend on PYTHONPATH. No gateway writes or inference.
    from price_feeds.models_dev import model_table
    from price_feeds.rates import collect

    with httpx.Client(base_url="http://127.0.0.1:8100", timeout=15) as client:
        provider = fetch_provider(client, "cerebras")
    tables = collect(
        (m.provider, m.upstream_id, model_table(cost))
        for m in provider.models
        if (cost := token_table(m))
    )
    print(json.dumps(tables["cerebras/inkling-2-small"], indent=2))
