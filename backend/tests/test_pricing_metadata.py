"""Contract checks for cached prices and the scope of a usable tariff."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from catalog.schemas.catalog import Catalog, ModelMetadata, Offering
from catalog.schemas.discovery import SearchFilters
from catalog.schemas.pricing import Multiplier, Rate
from catalog.schemas.publication import Shard
from catalog.services.discovery import preview, search
from catalog.services.publication import Publication
from catalog.services.schedule import schedule
from catalog.sources.listings import listing, tokens
from tests.documents import DEEPSEEK
from tests.test_documents import parse
from tests.test_estimates import quote
from tests.test_tariff_boundaries import URL, offering

AT = datetime(2027, 1, 4, 0, 59, 59, tzinfo=UTC)


def test_per_model_price_expiry_follows_the_clock_and_propagates() -> None:
    (flash,) = parse("deepseek", DEEPSEEK)
    other = offering(
        multipliers=[
            Multiplier(when={"utc_hours": {"gte": "03:30"}}, factor=Decimal(3))
        ]
    )
    static = offering()
    static.upstream_id = "org/constant"
    raw = Catalog(models=[flash, other, static], sources=[])
    initial = Publication(raw, b"[]", AT)
    peak = datetime(2027, 1, 4, 1, tzinfo=UTC)
    assert initial.until == peak
    first, second, third = initial.catalog.models
    assert first.valid_until == peak
    assert second.valid_until == peak.replace(hour=3, minute=30)
    assert third.valid_until is None and flash.valid_until is None
    assert first.prices and first.prices.input == Decimal("0.5")
    assert preview(first).valid_until == peak
    (summary,) = search(initial.view(), SearchFilters(provider="deepseek")).results
    assert summary.valid_until == peak
    shard = Shard.model_validate_json(initial.shard("deepseek")[1].body)
    assert shard.models[0].valid_until == peak
    assert quote(first, at=AT, input_tokens=1).valid_until == peak
    new = Publication(raw, b"[]", peak)
    after = new.catalog.models[0]
    assert after.prices and after.prices.input == Decimal(1)
    assert after.valid_until == peak.replace(hour=4)
    assert quote(first, at=peak, input_tokens=1).valid_until == after.valid_until
    assert initial.shard("deepseek")[0].sha256 != new.shard("deepseek")[0].sha256
    assert initial.shard("alpha")[0].sha256 == new.shard("alpha")[0].sha256


@pytest.mark.parametrize(
    ("op", "when", "hour", "minute", "day"),
    [
        ("lt", "01:00", 1, 0, 4),
        ("lte", "00:59", 1, 0, 4),
        ("gt", "00:59", 1, 0, 4),
        ("equals", "00:59", 1, 0, 4),
        ("gte", "00:15", 0, 0, 5),
    ],
)
def test_validity_inclusive_and_midnight_clock_boundaries(
    op: str,
    when: str,
    hour: int,
    minute: int,
    day: int,
) -> None:
    row = offering(
        multipliers=[Multiplier(when={"utc_hours": {op: when}}, factor=Decimal(2))]
    )
    (entry,), _ = schedule([row], AT)
    assert entry.valid_until == datetime(2027, 1, day, hour, minute, tzinfo=UTC)


def test_expired_or_unresolved_tariff_cannot_advertise_current_rates() -> None:
    row = offering()
    assert row.tariff
    row.tariff.effective_until = date(2027, 1, 7)
    (entry,), _ = schedule([row], AT)
    assert entry.valid_until == datetime(2027, 1, 7, tzinfo=UTC)
    (expired,), _ = schedule([row], AT.replace(day=7))
    assert expired.valid_until is None and expired.pricing_status == "unknown"
    assert expired.priced_components == [] and not expired.has_rates
    assert quote(row, at=AT.replace(day=8), input_tokens=1).valid_until is None


def project(item: Offering) -> Offering:
    (entry,), _ = schedule([item], AT)
    return entry


def test_partial_primary_pricing_is_visible_in_every_public_projection() -> None:
    item = listing(
        "host",
        "Host",
        URL,
        "id",
        [
            Rate(
                modality="web_search",
                direction="request",
                unit="search",
                quantity=1000,
                price=Decimal(10),
            ),
            Rate(
                modality="image",
                direction="input",
                unit="image",
                quantity=1,
                price=Decimal(0),
            ),
        ],
    )
    publication = Publication(Catalog(models=[item], sources=[]), b"[]", AT)
    (entry,) = publication.catalog.models
    (summary,) = search(publication.view(), SearchFilters(priced=True)).results
    for m in (entry, summary, preview(entry)):
        assert m.has_rates and m.pricing_status == "partial"
        assert m.priced_components == ["image_input", "web_search"]
        assert m.missing_components == ["text_input", "text_output"]
    assert quote(entry, input_images=1).total == Decimal(0)
    assert quote(entry, input_tokens=1).total is None


@pytest.mark.parametrize(
    ("kind", "rates", "status", "missing"),
    [
        ("chat", [], "unknown", ["text_input", "text_output"]),
        ("chat", tokens(Decimal(0), Decimal(0)), "complete", []),
        ("chat", tokens(Decimal(0), Decimal(0))[:1], "partial", ["text_output"]),
        ("decision", tokens(Decimal(1), Decimal(2)), "complete", []),
        ("embedding", tokens(Decimal(1), Decimal(2))[:1], "complete", []),
        ("image", tokens(Decimal(1), Decimal(2)), "partial", ["image_output"]),
    ],
)
def test_components_respect_operation_and_free_charges(
    kind: str,
    rates: list[Rate],
    status: str,
    missing: list[str],
) -> None:
    result = project(listing("host", "Host", URL, "id", rates, kind=kind))
    assert result.pricing_status == status and result.missing_components == missing


@pytest.mark.parametrize(
    ("provider", "key", "kind"),
    [
        ("openai", "omni-moderation-latest", "moderation"),
        ("mistral", "mistral-moderation-2603", "moderation"),
        ("mistral", "mistral-ocr-2512", "extraction"),
        ("mistral", "mistral-ocr-4-1", "extraction"),
        ("other", "omni-moderation-latest", "chat"),
        ("other", "ocr-chat", "chat"),
    ],
)
def test_specialist_types_are_scoped_to_the_authority(
    provider: str, key: str, kind: str
) -> None:
    item = listing(provider, "Example", URL, key, [], name="Not a hint")
    assert project(item).model_type == kind


def test_aliases_converge_in_listings_metadata_and_filters() -> None:
    from tests.test_tariffs import listing as router_model

    for kind in ("embedding", "decision"):
        for alias in (kind, kind + "s"):
            entry = router_model({"prompt": "0.00001", "completion": "0.00002"}, alias)
            assert entry.outputs == [kind] and entry.model_type == kind
            if kind == "embedding":
                assert entry.tariff and [r.direction for r in entry.tariff.rates] == [
                    "input"
                ]
            else:
                assert entry.prices and entry.prices.output == 20
        metadata = ModelMetadata(
            id=kind,
            name="Example",
            type=kind + "s",
            modalities={"output": [kind + "s", kind]},
        )
        assert metadata.type == kind and metadata.modalities == {"output": [kind]}
        index = Publication(Catalog(models=[entry], sources=[]), b"[]", AT).view()
        assert search(index, SearchFilters(type=[kind], output=[kind])).total == 1


def test_price_scope_never_combines_routes_or_promises_a_variable_total() -> None:
    from catalog.schemas.catalog import Route
    from catalog.schemas.pricing import Tariff

    row = offering()
    assert row.tariff
    row.tariff.notes = ["Rates depend on route."]
    assert project(row).pricing_status == "partial"
    empty = listing(
        "host",
        "Example",
        URL,
        "routed",
        [],
        routes=[
            Route(
                id="a",
                source=URL,
                tariff=Tariff(rates=tokens(Decimal(1), Decimal(2))[:1]),
            ),
            Route(
                id="b",
                source=URL,
                tariff=Tariff(rates=tokens(Decimal(2), Decimal(3))[1:]),
            ),
        ],
    )
    entry = project(empty)
    assert entry.pricing_status == "partial" and entry.has_rates
    assert (
        entry.missing_components == ["text_input", "text_output"]
        and not entry.priced_components
    )


def test_normalized_aliases_do_not_generate_history() -> None:
    from catalog.schemas.changes import ChangeState
    from catalog.services.history import changes

    older = ChangeState(
        name="Vectors", status="active", source=URL, outputs=["embeddings"]
    )
    newer = ChangeState(
        name="Vectors", status="active", source=URL, outputs=["embedding"]
    )
    assert not changes(older, newer)


def test_expired_tariff_clears_cached_deadline() -> None:
    prior = project(offering())
    assert prior.tariff
    prior.tariff.effective_until = AT.date()
    prior.valid_until = AT
    assert project(prior).valid_until is None


def test_no_price_has_no_cache_deadline() -> None:
    from catalog.services.schedule import price_window

    item = listing("example", "Example", URL, "unknown", [])
    assert price_window(item, AT) == (False, None)
    assert quote(item, at=AT, input_tokens=10).valid_until is None


def test_validity_stops_at_first_of_review_retirement_and_tariff_end() -> None:
    from catalog.schemas.pricing import PriceReview
    from catalog.services.schedule import price_window

    row = offering()
    assert row.tariff
    row.tariff.effective_until = date(2027, 1, 7)
    row.price_review = PriceReview(
        reviewed=date(2027, 1, 1), expires=date(2027, 1, 6), reason="Verified"
    )
    assert price_window(row, AT) == (False, datetime(2027, 1, 6, tzinfo=UTC))
    row.retirement = date(2027, 1, 5)
    assert price_window(row, AT) == (False, datetime(2027, 1, 5, tzinfo=UTC))


def test_text_placeholder_does_not_override_embedding_output_in_search_or_shards() -> (
    None
):
    ids = [
        "text-embedding-3-large",
        "text-embedding-3-small",
        "text-embedding-ada-002",
        "mistral-embed",
    ]
    models = [
        listing(
            "openai" if key.startswith("text-") else "mistral",
            "Provider",
            URL,
            key,
            [],
            kind="embedding",
            inputs=["text"],
            outputs=["text"],
        )
        for key in ids
    ]
    models.append(
        listing(
            "other",
            "Other",
            URL,
            "text-embedding-3-large",
            [],
            kind="chat",
            outputs=["text"],
        )
    )
    read = Publication(Catalog(models=models, sources=[]), b"[]", AT)
    assert {
        m.upstream_id
        for m in search(read.view(), SearchFilters(output=["embedding"])).results
    } == set(ids)
    assert [
        m.provider for m in search(read.view(), SearchFilters(output=["text"])).results
    ] == ["other"]
    for provider in ("openai", "mistral"):
        shard = Shard.model_validate_json(read.shard(provider)[1].body)
        assert all(row.outputs == ["embedding"] for row in shard.models)


def test_search_returns_the_retirement_date_on_both_sides_of_shutdown() -> None:
    row = offering()
    row.retirement = AT.date()
    row.status = "deprecated"
    for instant, status in ((AT.replace(day=3), "deprecated"), (AT, "retired")):
        current = Publication(Catalog(models=[row], sources=[]), b"[]", instant)
        (summary,) = search(current.view(), SearchFilters()).results
        assert summary.status == status
        assert summary.model_dump(mode="json")["retirement"] == "2027-01-04"
