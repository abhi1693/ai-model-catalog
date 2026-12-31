import asyncio
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from catalog.schemas.catalog import Catalog, Source
from catalog.schemas.changes import ChangeQuery
from catalog.schemas.pricing import CacheCost
from catalog.services.corrections import corrected
from catalog.services.discovery import select
from catalog.services.history import History
from catalog.services.refresh import refresh
from catalog.sources.feeds import ComparisonFeed
from catalog.sources.listings import listing, tokens
from catalog.sources.registry import DEFAULT_SOURCES, SourceRegistry
from tests.references import GENAI, LLM, PORTKEY, genai, llm, portkey
from tests.test_estimates import quote
from tests.test_sources import URL

KEY = "lab/Test"
PORT = PORTKEY + "openai.json"


def feed(url: str) -> ComparisonFeed:
    matches = [f for f in DEFAULT_SOURCES.comparisons if f.url == url]
    assert len(matches) == 1
    return matches[0]


def test_genai_prices_only_selects_exact_current_standard_token_pairs() -> None:
    table = {
        "input_mtok": {"base": 1.25, "tiers": [{"start": 100, "price": 2}]},
        "output_mtok": 5,
        "cache_read_mtok": 0.25,
    }
    models: Sequence[Mapping[str, object]] = [
        {"id": KEY, "match": {"starts_with": "lab/"}, "prices": table},
        {
            "id": "dated",
            "prices": [
                {"prices": {"input_mtok": 9, "output_mtok": 99}},
                {"constraint": {"start_date": "2025-01-01"}, "prices": table},
            ],
        },
        {
            "id": "clock",
            "prices": [
                {"prices": table},
                {
                    "constraint": {"start_time": "01:00", "end_time": "02:00"},
                    "prices": table,
                },
            ],
        },
        {"id": "ambiguous", "prices": table},
        {"id": "ambiguous", "prices": {"input_mtok": 1, "output_mtok": 3}},
        {"id": "search", "prices": {"web_searches_kcount": 3}},
        {
            "id": "future",
            "prices": [{"constraint": {"start_date": "2999-01-01"}, "prices": table}],
        },
        {"id": "foo/../bar", "prices": table},
    ]
    records = feed(GENAI).parse(json.dumps(genai(models, "google")).encode())
    assert {(r.provider, r.upstream_id) for r in records} == {
        ("gemini", KEY),
        ("gemini", "dated"),
    }
    for r in records:
        assert r.rates.input == Decimal("1.25") and r.rates.output == Decimal(5)
        assert r.rates.cache_read == Decimal("0.25")
    with pytest.raises(ValueError):
        feed(GENAI).parse(json.dumps(genai(models)).replace("1000000", "1000").encode())


def test_portkey_converts_cents_per_token_and_ignores_default_or_formula_rates() -> (
    None
):
    source = portkey(KEY)
    computed = {"request_token": {"price": 1}, "response_token": {"price": 2}}
    source["formula"] = {
        "pricing_config": {"pay_as_you_go": computed, "calculate": {"request": "other"}}
    }
    source["placeholder"] = {
        "pricing_config": {
            "pay_as_you_go": {
                "request_token": {"price": 0},
                "response_token": {"price": 0},
            }
        }
    }
    source["variation"] = {
        "pricing_config": {"pay_as_you_go": computed},
        "custom_pricing": {
            "regions": {"eu": {"execution_modes": {"standard": computed}}}
        },
    }
    source["batch-only"] = {"pricing_config": {"batch_config": computed}}
    (price,) = feed(PORT).parse(json.dumps(source).encode())
    assert (price.provider, price.upstream_id) == ("openai", KEY)
    assert price.rates.input == Decimal("1.25") and price.rates.output == Decimal(5)
    assert price.rates.cache_read == Decimal("0.25")
    with pytest.raises(ValueError):
        feed(PORT).parse(json.dumps(portkey(KEY, "EUR")).encode())


def test_llm_prices_skip_high_context_and_unverified_vendor_names() -> None:
    reference = {"vendor": "google", "id": "test", "input": 1, "output": 2}
    data = {
        "updated_at": "2025-01-01",
        "prices": [
            {**reference, "name": "Test ≤200k", "input_cached": None},
            {**reference, "name": "Test >200k", "id": "test-200k"},
            {**reference, "vendor": "unknown", "id": "other", "name": "Other"},
            {**reference, "id": "conditional", "name": "Test image tokens"},
        ],
    }
    (price,) = feed(LLM).parse(json.dumps(data).encode())
    assert (price.provider, price.upstream_id) == ("gemini", "test")
    assert price.rates.input == Decimal(1) and price.rates.cache_read is None


@pytest.mark.parametrize("url", [LLM, GENAI, PORT])
def test_comparison_sources_reject_duplicate_keys_or_invalid_documents(
    url: str,
) -> None:
    with pytest.raises(ValueError):
        feed(url).parse(b'{"prices": [], "prices": []}')


def test_references_are_independent_and_cannot_override_prices_or_disable_history(
    tmp_path: Path,
) -> None:
    amount = Decimal("1.25")

    async def directory(
        _client: httpx.AsyncClient, _path: Path, _direct: frozenset[str]
    ) -> Catalog:
        return Catalog(
            models=[
                listing(
                    "openai",
                    "OpenAI",
                    URL,
                    KEY,
                    tokens(amount, Decimal(5), CacheCost(read=Decimal("0.25"))),
                ),
                listing("openai", "OpenAI", URL, KEY.lower(), []),
                listing("other", "Other", URL, KEY, tokens(amount, Decimal(5))),
            ],
            sources=[
                Source(
                    name="Primary", url=URL, checked_at=datetime.now(UTC), stale=False
                )
            ],
        )

    registry = SourceRegistry(
        directories=(directory,), comparisons=tuple(feed(u) for u in (GENAI, LLM, PORT))
    )
    data = {
        GENAI: genai([{"id": KEY, "prices": {"input_mtok": 1.25, "output_mtok": 5}}]),
        LLM: llm(KEY),
        PORT: portkey(KEY),
    }

    def collect(bad: bool = False) -> Catalog:
        def respond(req: httpx.Request) -> httpx.Response:
            url = str(req.url)
            if bad:
                if url == GENAI:
                    assert req.headers["If-None-Match"] == '"a"'
                    return httpx.Response(304)
                if url == PORT:
                    return httpx.Response(503)
                return httpx.Response(200, json=llm(KEY, "2025-01-01"))
            return httpx.Response(200, json=data[url], headers={"ETag": '"a"'})

        return asyncio.run(
            refresh(tmp_path, httpx.MockTransport(respond), sources=registry)
        )

    initial = collect()
    primary, missing, other = initial.models
    assert (
        len(primary.comparisons) == 3
        and not other.comparisons
        and not missing.comparisons
    )
    assert not missing.has_rates and quote(missing, input_tokens=1).total is None
    assert primary.price_source == URL and quote(
        primary, input_tokens=1000
    ).total == Decimal("0.00125")
    normal, external, port = primary.comparisons
    assert normal.differences == port.differences == []
    assert external.differences == ["output"] and external.source == LLM
    assert external.input == Decimal("1.25") and external.output == Decimal(6)
    assert external.cache_read == Decimal("0.25")
    assert str(initial.sources[2].published_on) == "2025-02-01"
    assert (
        len(select(initial, [primary]).sources) == 4
        and len(select(initial, [other]).sources) == 1
    )
    rules = [
        {
            "mode": "replace",
            "source": "https://example.net/verified",
            "reason": "Confirmed the published completion price",
            "provider": "openai",
            "upstream_id": KEY,
            "reviewed": "2025-03-01",
            "expires": "2025-03-10",
            "tariff": {
                "rates": [
                    r.model_dump(mode="json")
                    for r in tokens(Decimal("1.25"), Decimal(6))
                ]
            },
        }
    ]
    fixed = corrected(
        [primary], json.dumps(rules).encode(), datetime(2025, 3, 2, tzinfo=UTC).date()
    )[0]
    assert fixed.comparisons[0].differences == ["output"]
    assert fixed.comparisons[1].differences == []
    assert fixed.comparisons[1].output == Decimal(6)
    assert external.differences == ["output"]
    store = History(tmp_path)
    now = datetime.now(UTC)
    store.record(initial, now)
    amount = Decimal(2)
    newer = collect(True)
    assert [s.stale for s in newer.sources] == [False, False, True, True]
    for i in (2, 3):
        assert initial.sources[i].checked_at == newer.sources[i].checked_at
    assert newer.models[0].comparisons[1].differences == ["input", "output"]
    store.record(newer, now + timedelta(minutes=30))
    assert store.read(ChangeQuery(provider="openai", kind="price")).items


@pytest.mark.parametrize("base", ["lt-200k", "lte-272k"])
def test_portkey_uses_only_the_lowest_standard_tier_and_skips_timed_quotes(
    base: str,
) -> None:
    tier = {
        "pricing_config": {
            "pay_as_you_go": {
                "request_token": {"price": 0.0002},
                "response_token": {"price": 0.0007},
            }
        }
    }
    standard = {
        "context_tiers": {
            base: tier,
            "gt-272k": {"pricing_config": {"currency": "USD"}},
        }
    }

    def variant(modes: dict[str, object]) -> dict[str, object]:
        return {
            "pricing_config": {},
            "custom_pricing": {"regions": {"default": {"execution_modes": modes}}},
        }

    source = portkey(KEY)
    source[KEY] = variant({"standard": standard, "batch": {}})
    source["alternate"] = variant({"standard": tier, "off_peak": tier})
    source["ambiguous"] = variant(
        {"standard": {"context_tiers": {"lt-4k": tier, "lte-32k": tier}}}
    )
    source["unknown"] = variant({"standard": {"unverified": {}}})
    (value,) = feed(PORT).parse(json.dumps(source).encode())
    assert value.upstream_id == KEY
    assert value.rates.input == Decimal(2) and value.rates.output == Decimal(7)


@pytest.mark.parametrize("payload", [b"[]", b'{"prices":null}', b'{"prices":["item"]}'])
def test_malformed_price_documents_are_rejected(payload: bytes) -> None:
    with pytest.raises(TypeError):
        feed(LLM).parse(payload)


def test_unsupported_provider_and_ambiguous_tokens_cannot_confirm_an_amount() -> None:
    test_row: dict[str, object] = {
        "id": KEY,
        "prices": {"input_mtok": {"base": 1, "tiers": []}, "output_mtok": 5},
    }
    assert not feed(GENAI).parse(json.dumps(genai([test_row], "unspecified")).encode())
    with pytest.raises(ValueError, match="Ambiguous"):
        feed(GENAI).parse(json.dumps(genai([test_row])).encode())
    data = portkey(KEY)
    data[KEY] = {
        "pricing_config": {
            "pay_as_you_go": {
                "request_token": {"price": 0.0001, "unit": "second"},
                "response_token": {"price": 1},
            }
        }
    }
    assert not feed(PORT).parse(json.dumps(data).encode())


def test_portkey_rounds_only_serialization_noise_and_preserves_small_real_differences() -> (
    None
):
    from catalog.schemas.pricing import Rates
    from catalog.services.evidence import compare

    body = b"""{
        "default":{"pricing_config":{"currency":"USD"}},
        "example":{"pricing_config":{"pay_as_you_go":{
            "request_token":{"price":0.000029999999999999997},
            "response_token":{"price":0.00009000000000000001},
            "cache_read_input_token":{"price":0.000003000001}
        }}}
    }"""
    (price,) = feed(PORT).parse(body)
    reference = Rates(
        input=Decimal("0.30"), output=Decimal("0.90"), cache_read=Decimal("0.03")
    )
    assert (
        price.rates.input == reference.input and price.rates.output == reference.output
    )
    assert price.rates.cache_read == Decimal("0.03000001")
    assert compare(reference, price.rates, PORT).differences == ["cache_read"]


def test_names_and_dates_must_be_nonempty_strings() -> None:
    from catalog.sources.llm_prices import published_on

    with pytest.raises(TypeError):
        published_on(b'{"updated_at":20250101}')
    with pytest.raises(TypeError):
        feed(LLM).parse(
            b'{"prices":[{"vendor":"openai","id":"a","name":null,"input":1,"output":2}]}'
        )
    model: dict[str, object] = {
        "id": KEY,
        "prices": [
            {
                "constraint": {"start_date": 20250101},
                "prices": {"input_mtok": 1, "output_mtok": 2},
            }
        ],
    }
    with pytest.raises(TypeError):
        feed(GENAI).parse(json.dumps(genai([model])).encode())
