"""Read-only proof of AI Gateway's existing pricing parser against a catalog shard."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from urllib.parse import quote

import httpx

from catalog.schemas.catalog import Offering, Source
from catalog.schemas.estimates import Estimate, Workload
from catalog.schemas.publication import Manifest, Shard
from catalog.services.estimates import estimate


def verified(client: httpx.Client, provider: str) -> tuple[Shard, list[Source]]:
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
    return shard, manifest.sources


def fetch_provider(client: httpx.Client, provider: str) -> Shard:
    return verified(client, provider)[0]


def estimate_from_feed(
    client: httpx.Client, provider: str, upstream_id: str, workload: Workload
) -> Estimate:
    """Resolve a full charge locally from a verified revision, without inference."""
    shard, sources = verified(client, provider)
    model = next((m for m in shard.models if m.upstream_id == upstream_id), None)
    if model is None:
        raise ValueError("Unknown upstream ID")
    urls = {model.source, model.price_source, *(r.source for r in model.routes)}
    if model.tariff:
        urls.update(r.source for r in model.tariff.rates if r.source)
    evidence = [s for s in sources if s.url in urls]
    verified_urls = {s.url for s in evidence if s.checked_at and not s.stale}
    if model.price_review:
        urls.discard(model.price_source)
    if urls - {None} - verified_urls:
        raise ValueError("Unverified charge source")
    return estimate(model, workload, evidence)


def token_table(model: Offering) -> dict[str, object] | None:
    """Only project complete text tables without additional billing rules."""
    if (
        model.access != "api"
        or model.status in {"missing", "retired"}
        or model.model_type != "chat"
        or model.outputs != ["text"]
        or not model.prices
        or model.routes
        or (
            model.tariff
            and (
                model.tariff.multipliers
                or model.tariff.notes
                or model.tariff.effective_from
                or model.tariff.effective_until
                or any(
                    r.modality != "text"
                    or r.unit != "token"
                    or r.overrides
                    or r.multipliers
                    or r.minimum
                    or r.require_match
                    or r.cache
                    and (
                        r.cache.storage is not None
                        or r.cache.explicit
                        or isinstance(r.cache.write, dict)
                    )
                    for r in model.tariff.rates
                )
            )
        )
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
