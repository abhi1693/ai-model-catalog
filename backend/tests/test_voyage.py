"""Voyage charges for processed input, without generated text tokens."""

from decimal import Decimal

import httpx
import pytest

from catalog.services.refresh import refresh
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry, source_origin
from catalog.sources.selection import Selection
from tests.rate_fixtures import VOYAGE
from tests.test_documents import parse
from tests.test_estimates import quote

URL = "https://docs.voyageai.com/docs/pricing.md"


def test_voyage_exact_ids_kinds_and_batch_eligibility() -> None:
    models = {m.upstream_id: m for m in parse("voyage", VOYAGE)}
    assert len(models) == 9
    assert source_origin(URL, "voyage") == "official"
    vector = models["voyage-4"]
    assert vector.provider_name == "Voyage AI" and vector.price_source == URL
    assert vector.model_type == "embedding" and vector.outputs == ["embedding"]
    assert quote(vector, input_tokens=10000).total == Decimal("0.0006")
    assert quote(vector, input_tokens=10000, batch=True).total == Decimal("0.000402")
    assert quote(vector, input_tokens=1, output_tokens=1).total is None
    for key in ("voyage-law-2", "voyage-finance-2"):
        assert quote(models[key], input_tokens=10000).total == Decimal("0.0012")
        assert quote(models[key], input_tokens=10000, batch=True).total is None
    assert models["voyage-01"].status == "deprecated"
    assert (
        models["voyage-01"].notice_source
        == "https://docs.voyageai.com/docs/embeddings.md"
    )
    assert models["voyage-2"].status == "active"


def test_voyage_rerank_is_per_processed_token_even_on_mixed_legacy_rows() -> None:
    models = {m.upstream_id: m for m in parse("voyage", VOYAGE)}
    rank = models["rerank-3"]
    assert rank.model_type == "reranking" and rank.outputs == ["reranking"]
    assert rank.summary and "once per document" in rank.summary
    assert quote(rank, input_tokens=2500, requests=2).total == Decimal("0.00025")
    assert quote(rank, input_tokens=2500, batch=True).total is None
    old = models["rerank-2.5-lite"]
    assert old.model_type == "reranking"
    assert quote(old, input_tokens=100000, batch=True).total == Decimal("0.00134")
    assert models["voyage-3-lite"].model_type == "embedding"


def test_voyage_multimodal_uses_processed_megapixels_and_text() -> None:
    model = next(
        m for m in parse("voyage", VOYAGE) if m.upstream_id == "voyage-multimodal-3.5"
    )
    assert model.summary and "video" in model.inputs
    assert "0.05" in model.summary and "2 MP" in model.summary
    assert quote(model, input_megapixels=0.05).total == Decimal("0.00003")
    # Two 4MP images processed at the 2MP ceiling, plus 1,000 text tokens.
    assert quote(model, input_megapixels=4, input_tokens=1000).total == Decimal(
        "0.00252"
    )
    assert quote(model, images=2).total is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Price per thousand tokens", "Price per hundred tokens"),
        ("$0.00012", "$0.0001"),
        ("$0.06", "N/A"),
        ("voyage-4", "Voyage 4"),
        ("voyage-law-2", "voyage-4"),
        ("rerank-3", "voyage-3"),
        ("`voyage-2`", "unknown"),
        ("33% discount", "110% discount"),
        ("33% discount", "new discount"),
        ("Price per billion pixels", "Price per million pixels"),
        ("2 million pixels", "4 million pixels"),
        ("# Text Embeddings", "# Trial"),
        ("## Older models", "## Other"),
        ("| `rerank-3` |", "| `rerank-3` | $0.50 |"),
    ],
)
def test_inconsistent_voyage_sheet_is_not_published(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse("voyage", VOYAGE.replace(old, new, 1))


@pytest.mark.anyio
async def test_voyage_sync_works_without_a_directory_and_preserves_batch_on_outage() -> (
    None
):
    scope = Selection(providers=frozenset(["voyage"]))
    selected = DEFAULT_SOURCES.selected(scope)
    assert len(selected.providers) == 1
    sources = SourceRegistry(providers=selected.providers)
    replies = iter(
        [
            httpx.Response(200, text=VOYAGE),
            httpx.Response(500),
            httpx.Response(200, text=VOYAGE.split("# Rerankers")[0]),
        ]
    )

    def load(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == URL
        return next(replies)

    transport = httpx.MockTransport(load)
    fresh = await refresh(transport, sources=sources, selection=scope)
    assert not fresh.sources[0].stale and len(fresh.models) == 9
    for _ in range(2):
        stale = await refresh(transport, sources=sources, selection=scope)
        assert (
            stale.sources[0].stale
            and stale.sources[0].checked_at == fresh.sources[0].checked_at
        )
        model = next(m for m in stale.models if m.upstream_id == "voyage-4")
        assert quote(model, input_tokens=10000, batch=True).total == Decimal("0.000402")
