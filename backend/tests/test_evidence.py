import asyncio
from decimal import Decimal
from pathlib import Path

import httpx

from catalog.schemas.catalog import Catalog, Source
from catalog.schemas.pricing import Multiplier
from catalog.services.discovery import select
from catalog.services.merge import enrich
from catalog.services.refresh import refresh
from catalog.sources import litellm
from catalog.sources.listings import listing, tokens
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry
from tests.test_estimates import quote


def test_reference_map_preserves_id_case_and_never_creates_or_prices_a_listing(
    tmp_path: Path,
) -> None:
    feed = litellm.feed
    assert feed in DEFAULT_SOURCES.comparisons

    async def source(
        _client: httpx.AsyncClient, _path: Path, _direct: frozenset[str]
    ) -> Catalog:
        url = "https://example.org/v1"
        rows = [
            listing("groq", "Groq", url, "lab/Test", tokens(Decimal(1), Decimal(5))),
            listing("groq", "Groq", url, "lab/test", []),
            listing("other", "Other", url, "lab/Test", tokens(Decimal(1), Decimal(5))),
        ]
        return Catalog(
            models=rows,
            sources=[Source(name="Example", url=url, stale=False, checked_at=None)],
        )

    record = {
        "litellm_provider": "groq",
        "mode": "chat",
        "input_cost_per_token": "0",
        "output_cost_per_token": "0.000005",
    }

    def fetch(data: object) -> Catalog:
        return asyncio.run(
            refresh(
                tmp_path,
                httpx.MockTransport(lambda r: httpx.Response(200, json=data)),
                sources=SourceRegistry(directories=(source,), comparisons=(feed,)),
            )
        )

    result = fetch(
        {
            "groq/lab/Test": record,
            "groq/lab/test": record,
            "groq/new": record,
            "groq/skip": {**record, "mode": "audio_transcription"},
        }
    )
    direct, missing, unrelated = result.models
    assert direct.prices is not None
    assert direct.upstream_id == "lab/Test" and direct.prices.input == Decimal(1)
    (evidence,) = direct.comparisons
    assert (
        evidence.input == Decimal(0)
        and evidence.output == Decimal(5)
        and evidence.source == feed.url
    )
    assert evidence.differences == ["input"]
    assert missing.prices is None and not missing.has_rates and not missing.comparisons
    assert not unrelated.comparisons and len(select(result, [direct]).sources) == 2
    fallback = fetch({"groq/invalid": {**record, "output_cost_per_token": -1}})
    assert fallback.models[0].comparisons == direct.comparisons
    assert next(s for s in fallback.sources if s.url == feed.url).stale
    assert quote(fallback.models[0], input_tokens=1000).total == Decimal("0.001")


def test_direct_evidence_preserves_directory_metadata_and_independent_rules() -> None:
    from catalog.schemas.pricing import Rate
    from catalog.sources.documents import openai
    from tests.documents import OPENAI

    (row,) = openai.parse(OPENAI.encode())
    image_discount: dict[str, object] = {"image": Decimal("0.5")}
    other = listing(
        "openai",
        "OpenAI",
        "https://directory.example/",
        "example-a",
        [
            *tokens(Decimal(9), Decimal(9)),
            Rate(
                modality="image",
                direction="output",
                unit="image",
                quantity=1,
                price=Decimal("0.2"),
            ),
        ],
        multipliers=[
            Multiplier(when={"batch": {"equals": True}}, factor=image_discount)
        ],
        name="Detailed",
        status="preview",
        inputs=["text", "image"],
    )
    model = enrich(row, other, pricing_only=True)
    assert (
        model.name == "Detailed"
        and model.status == "preview"
        and "image" in model.inputs
    )
    assert model.prices is not None
    assert model.price_source == row.source and model.prices.input == Decimal(1)
    assert model.comparisons[0].differences == ["input", "output"]
    assert quote(model, input_tokens=1000, batch=True, images=1).total == Decimal(
        "0.1005"
    )
    assert other.prices is not None
    assert other.prices.input == Decimal(9) and not other.comparisons


def test_retain_richer_rates_when_a_document_confirms_the_base_pair() -> None:
    from catalog.sources.documents import together
    from tests.documents import TOGETHER

    (row,) = together.parse(TOGETHER.encode())
    details = listing(
        "together",
        "Together",
        "https://directory.example/",
        row.upstream_id,
        tokens(Decimal("1.5"), Decimal(3)),
        multipliers=[
            Multiplier(when={"region": {"equals": "us"}}, factor=Decimal("1.3"))
        ],
    )
    model = enrich(row, details, pricing_only=True)
    assert (
        model.price_source == details.source
        and model.comparisons[0].source == row.source
    )
    assert model.comparisons[0].differences == []
    assert quote(model, input_tokens=1000, region="us").total == Decimal("0.00195")


def test_supplemental_charge_carries_only_factors_that_can_affect_it() -> None:
    from catalog.schemas.pricing import Rate

    direct = listing(
        "example",
        "Example",
        "https://example.org",
        "test",
        tokens(Decimal(2), Decimal(5)),
    )
    batch: dict[str, object] = {
        "text": "0.5",
        "image": {"input": "0.25", "output": "0.75"},
    }
    fast: dict[str, object] = {"text": "2", "image": {"input": "1.5"}}
    extra = listing(
        "example",
        "Example",
        "https://directory.example",
        "test",
        [
            *tokens(Decimal(3), Decimal(4)),
            Rate(
                modality="web_search",
                direction="request",
                unit="search",
                quantity=1000,
                price=Decimal(5),
            ),
            Rate(
                modality="image",
                direction="output",
                unit="image",
                quantity=1,
                price=Decimal("0.1"),
                multipliers=[
                    Multiplier(when={"region": {"equals": "us"}}, factor=Decimal(2))
                ],
            ),
        ],
        multipliers=[
            Multiplier(
                when={"batch": {"equals": True}},
                factor=batch,
            ),
            Multiplier(
                when={"service_tier": {"equals": "fast"}},
                factor=fast,
            ),
        ],
    )
    model = enrich(direct, extra)
    assert model.tariff is not None
    search, image = model.tariff.rates[-2:]
    assert not search.multipliers
    assert [r.factor for r in image.multipliers] == [
        {"image": {"output": "0.75"}},
        Decimal(2),
    ]
    assert quote(model, images=1, batch=True, region="us").total == Decimal("0.15")
    assert quote(model, images=1, service_tier="fast").total is None
    assert extra.tariff is not None
    factor = extra.tariff.multipliers[0].factor
    assert isinstance(factor, dict) and "text" in factor


def test_timed_rates_retain_the_standard_basis_for_price_comparisons() -> None:
    from datetime import UTC, datetime

    from catalog.services.schedule import schedule
    from catalog.sources.documents import deepseek
    from tests.documents import DEEPSEEK

    (row,) = deepseek.parse(DEEPSEEK.encode())
    other = listing(
        "deepseek",
        "DeepSeek",
        "https://directory.example/",
        row.upstream_id,
        tokens(Decimal("0.5"), Decimal(2)),
    )
    model = enrich(row, other, pricing_only=True)
    (active,), _ = schedule([model], datetime(2027, 1, 5, 2, tzinfo=UTC))
    assert active.prices is not None
    assert active.comparison_basis is not None
    assert active.prices.input == Decimal(1) and active.prices.output == Decimal(4)
    assert active.comparison_basis.input == Decimal(
        "0.5"
    ) and active.comparison_basis.output == Decimal(2)
    assert active.comparisons[0].differences == []
