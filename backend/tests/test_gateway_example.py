from decimal import Decimal
from hashlib import sha256

import httpx
import pytest

from catalog.schemas.catalog import Offering
from catalog.schemas.pricing import Prices
from examples.gateway_feed import fetch_provider, token_table


def test_gateway_adapter_preserves_exact_tiers_and_rejects_non_text_tables():
    model = Offering(
        provider="cerebras",
        provider_name="Cerebras",
        upstream_id="org/model",
        name="Example",
        status="listed",
        model_type="chat",
        outputs=["text"],
        source="https://example.org/rates",
        prices=Prices.model_validate(
            {
                "input": "0.1900",
                "output": "1.50",
                "tiers": [{"above_tokens": 128000, "input": "0.33", "output": "2.50"}],
            }
        ),
    )
    assert token_table(model) == {
        "input": Decimal("0.1900"),
        "output": Decimal("1.50"),
        "tiers": [
            {
                "input": Decimal("0.33"),
                "output": Decimal("2.5"),
                "tier": {"type": "context", "size": 128000},
            }
        ],
    }
    for unsupported in (
        {"access": "oauth_plan"},
        {"status": "retired"},
        {"outputs": ["image"]},
        {"prices": None},
    ):
        assert token_table(model.model_copy(update=unsupported)) is None


def test_consumer_checks_revision_identity_and_freshness_before_publishing():
    body = b'{"schema_version":1,"provider":{"id":"cerebras","name":"Cerebras"},"models":[{"provider":"cerebras","provider_name":"Cerebras","upstream_id":"org/model","source":"https://example.org/rates","name":"Example","status":"listed"}]}'
    entry = {
        "name": "Cerebras",
        "id": "cerebras",
        "types": [],
        "model_count": 1,
        "bytes": len(body),
        "sha256": sha256(body).hexdigest(),
        "path": "/v1/shards/cerebras.json",
    }
    source = {
        "url": "https://example.org/rates",
        "name": "test",
        "stale": False,
        "checked_at": "2026-12-01T00:00:00Z",
    }

    def feed(request):
        if request.url.path == "/v1/index.json":
            return httpx.Response(
                200,
                json={
                    "schema_version": 1,
                    "providers": {"cerebras": entry},
                    "sources": [source],
                },
            )
        assert request.url.path == entry["path"] and request.url.host == "example.test"
        return httpx.Response(200, content=body)

    with httpx.Client(
        base_url="https://example.test", transport=httpx.MockTransport(feed)
    ) as api:
        assert fetch_provider(api, "cerebras").models[0].upstream_id == "org/model"
        for key, value in [
            ("bytes", 0),
            ("sha256", "0" * 64),
            ("model_count", 3),
            ("path", "https://unexpected.test/other.json"),
        ]:
            saved = entry[key]
            entry[key] = value
            with pytest.raises(ValueError):
                fetch_provider(api, "cerebras")
            entry[key] = saved
        source["stale"] = True
        with pytest.raises(ValueError):
            fetch_provider(api, "cerebras")
