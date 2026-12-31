from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from catalog.api import application as api
from catalog.schemas.catalog import Catalog, Source
from catalog.sources.listings import listing, tokens
from tests.test_discovery import rpc

pytest_plugins = ["tests.test_rich"]
START = datetime(2027, 1, 5, tzinfo=UTC)
URL = "https://rates.example.org"


def sample(price="0", key="a/B", **fields):
    return listing(
        "alpha", "Alpha", URL, key, tokens(Decimal(price), Decimal(3)), **fields
    )


def book(*models, stale=False):
    return Catalog(
        models=list(models),
        sources=[Source(name="A", url=URL, checked_at=START, stale=stale)],
    )


def test_history_establishes_a_baseline_once_and_preserves_exact_prices(tmp_path):
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History

    query = ChangeQuery(provider="alpha", upstream_id="a/B")
    store = History(tmp_path)
    store.record(book(sample()), START)
    store.record(book(sample("0.000")), START + timedelta(minutes=10))
    store.record(book(sample("9"), stale=True), START + timedelta(minutes=15))
    store.record(book(), START + timedelta(minutes=20))
    page = store.read(query)
    assert (
        page.first_observed_at == START
        and page.last_price_change is None
        and page.items == []
    )
    when = START + timedelta(hours=1)
    store.record(book(sample("1.23", context=5000), sample(key="a/b")), when)
    page = History(tmp_path).read(query)
    assert page.last_price_change == when
    assert len(page.items) == 1
    assert page.items[0].kinds == ["price", "limits"]
    assert [d.label for d in page.items[0].details] == ["Input", "Context window"]
    assert page.items[0].details[0].before == "$0.00"
    assert page.items[0].details[0].after == "$1.23"
    assert page.items[0].before.prices.input == 0
    assert page.items[0].after.prices.input == Decimal("1.23")
    first = store.read(ChangeQuery(limit=1))
    assert first.has_more and first.items[0].kinds == ["listed"]
    rest = store.read(ChangeQuery(before=first.items[0].id))
    assert len(rest.items) == 1 and not rest.has_more
    assert not store.read(ChangeQuery(after=first.latest_id)).items
    assert len(store.read(ChangeQuery(kind="price", since=START)).items) == 1
    assert not store.read(ChangeQuery(since=when + timedelta(seconds=1))).items
    store.record(
        book(sample("1.23", context=5000, status="deprecated")),
        when + timedelta(minutes=1),
    )
    assert store.read(ChangeQuery(after=first.latest_id)).items[0].kinds == [
        "lifecycle"
    ]


def test_history_detects_cache_only_changes_and_ignores_plans(tmp_path):
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import CacheCost
    from catalog.services.history import History

    store = History(tmp_path)
    store.record(book(sample()), START)
    item = sample()
    item.tariff.rates[0].cache = CacheCost(write={"30m": Decimal("2.5")})
    store.record(
        book(item, sample(key="plan", access="oauth_plan")), START + timedelta(hours=1)
    )
    (event,) = store.read(ChangeQuery()).items
    assert event.details[0].label == "Cache write · 30m"
    assert event.kinds == ["price"] and event.after.tariff.rates[0].cache.write[
        "30m"
    ] == Decimal("2.5")


def test_change_feed_http_and_mcp_read_the_same_durable_data(remote):
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        path = "/v1/changes"
        params = {"provider": "alpha", "upstream_id": "org/model"}
        first = client.get(path, params=params)
        assert first.status_code == 200 and first.json()["first_observed_at"]
        assert first.json()["items"] == []
        for invalid in [
            {"limit": 0},
            {"limit": 51},
            {"after": -1},
            {"kind": "nonsense"},
            {"since": "2027-01-05"},
            {"extra": "no"},
        ]:
            assert client.get(path, params=invalid).status_code == 422
        result = rpc(
            client, "tools/call", {"name": "list_changes", "arguments": params}
        )
        assert result["structuredContent"]["items"] == []
        assert (
            result["structuredContent"]["first_observed_at"]
            == first.json()["first_observed_at"]
        )


def test_bad_history_file_isolated_from_catalog_requests(remote):
    (api.DATA / "history.sqlite3").write_bytes(b"bad database")
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        assert client.get("/v1/browse").is_success
        assert client.get("/v1/changes").status_code == 503


def test_change_groups_are_atomic_for_filters_cursors_and_search(tmp_path):
    from catalog.schemas.changes import ChangeQuery
    from catalog.services.history import History

    store = History(tmp_path)
    store.record(book(sample(name="Blue Moon")), START)
    store.record(
        book(
            sample(
                price="0.5",
                name="Blue Moon",
                status="deprecated",
                replacements=["next"],
                notice_source=URL,
                capabilities={"tools": True},
            )
        ),
        START + timedelta(hours=1),
    )
    store.record(
        book(sample(price="1", name="Blue Moon", capabilities={"tools": True})),
        START + timedelta(hours=2),
    )
    page = store.read(ChangeQuery(kind="lifecycle", limit=1))
    assert page.has_more and page.providers == ["alpha"]
    assert page.items[0].id == page.latest_id
    past = store.read(ChangeQuery(before=page.items[0].id, q="BLUE moon", compact=True))
    assert len(past.items) == 1 and not past.has_more
    (first,) = past.items
    assert first.kinds == ["price", "lifecycle", "capabilities", "evidence"]
    assert first.before is None and first.after is None and first.name == "Blue Moon"
    assert {d.label for d in first.details} >= {
        "Status",
        "Replacement",
        "Notice source",
        "Tools",
    }
    assert not store.read(ChangeQuery(q="%")).items
    assert len(store.read(ChangeQuery(q="ALPHA/A/b")).items) == 2
    assert not store.read(ChangeQuery(provider="Alpha")).items
    assert store.read(ChangeQuery(after=first.id)).items == page.items


def test_change_rss_is_filterable_conditional_and_escapes_untrusted_labels(
    remote, monkeypatch
):
    from xml.etree import ElementTree as xml

    monkeypatch.setenv("CATALOG_SITE_URL", "https://catalog.example")
    monkeypatch.setenv("CATALOG_API", "https://api.example")
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        path = "/v1/changes.rss"
        empty = client.get(path)
        assert empty.status_code == 200
        assert empty.headers["content-type"].startswith("application/rss+xml")
        assert xml.fromstring(empty.content).findall("./channel/item") == []
        store = api.app.state.history
        key = "lab/a&b ?#+"
        name = "A & B <test>"
        store.record(book(sample(key=key, name=name)), START)
        store.record(
            book(sample("0.45", key=key, name=name, context=10000)),
            START + timedelta(hours=1),
        )
        params = {"provider": "alpha", "q": "a&b", "kind": "price"}
        response = client.get(path, params=params)
        root = xml.fromstring(response.content)
        assert root.attrib["version"] == "2.0"
        channel = root.find("channel")
        assert channel.findtext("link").startswith("https://catalog.example/changes")
        assert (
            channel.find("{http://www.w3.org/2005/Atom}link")
            .attrib["href"]
            .startswith("https://api.example/v1/changes.rss?")
        )
        (item,) = channel.findall("item")
        assert name in item.findtext("title")
        assert (
            item.findtext("link")
            == "https://catalog.example/models/alpha/lab/a%26b%20%3F%23%2B"
        )
        assert "Input" in item.findtext("description") and "$0.45" in item.findtext(
            "description"
        )
        assert "Context window" in item.findtext("description")
        assert item.findtext("pubDate") == "Tue, 05 Jan 2027 01:00:00 GMT"
        assert item.find("guid").attrib["isPermaLink"] == "false"
        assert item.findtext("guid") == xml.fromstring(
            client.get(path).content
        ).findtext("channel/item/guid")
        assert (
            client.get(
                path, params=params, headers={"If-None-Match": response.headers["ETag"]}
            ).status_code
            == 304
        )
        assert client.head(path, params=params).headers["content-length"] == str(
            len(response.content)
        )
        assert client.get(path + "?kind=unknown").status_code == 422
        assert client.get(path + "?before=3").status_code == 422
        assert not xml.fromstring(client.get(path + "?provider=other").content).findall(
            "channel/item"
        )
        api.app.state.history = None
        assert client.get(path).status_code == 503


def test_rss_links_do_not_reflect_an_untrusted_host(remote, monkeypatch):
    monkeypatch.delenv("CATALOG_SITE_URL", raising=False)
    monkeypatch.delenv("CATALOG_API", raising=False)
    with TestClient(api.app, base_url="http://127.0.0.1:8100") as client:
        path = "/v1/changes.rss"
        assert "http://127.0.0.1:3000/changes" in client.get(path).text
        assert (
            "evil.example"
            not in client.get(path, headers={"Host": "evil.example"}).text
        )


def test_compact_history_reports_changes_to_conditional_rates_and_explicit_cache(
    tmp_path,
):
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import CacheCost, CacheRates, Multiplier, RateOverride
    from catalog.services.history import History

    row = sample()
    rate = row.tariff.rates[0]
    rate.overrides = [
        RateOverride(
            when={"batch": {"equals": True}, "context": {"gt": 10000}}, price=Decimal(2)
        )
    ]
    rate.cache = CacheCost(explicit=CacheRates(read=Decimal("0.5")))
    row.tariff.multipliers = [
        Multiplier(when={"region": {"equals": "us"}}, factor={"text": "1.1"})
    ]
    store = History(tmp_path)
    store.record(book(row), START)
    rate.overrides[0].price = Decimal(4)
    rate.cache.explicit.read = Decimal(0)
    row.tariff.multipliers[0].factor = {"text": "1.2"}
    store.record(book(row), START + timedelta(hours=1))
    (event,) = store.read(ChangeQuery(compact=True)).items
    assert event.kinds == ["price"] and event.before is None
    updates = {d.label: (d.before, d.after, d.unit) for d in event.details}
    assert updates["Batch · Context > 10,000 · Input"] == (
        "$2.00",
        "$4.00",
        "per 1M tokens",
    )
    assert updates["Explicit cache read"] == ("$0.50", "$0.00", "per 1M tokens")
    assert updates["Region us · Text"] == ("1.1×", "1.2×", None)


def test_unverified_additional_charge_cannot_create_a_price_event(tmp_path):
    from catalog.schemas.changes import ChangeQuery
    from catalog.schemas.pricing import Rate
    from catalog.services.history import History

    store = History(tmp_path)
    row = sample()
    store.record(book(row), START)
    url = "https://media.example"
    row.tariff.rates.append(
        Rate(
            modality="image",
            direction="output",
            unit="image",
            quantity=1,
            price=Decimal(1),
            source=url,
        )
    )
    latest = book(row)
    latest.sources.append(Source(name="Media", url=url, checked_at=START, stale=True))
    store.record(latest, START + timedelta(hours=1))
    assert not store.read(ChangeQuery()).items
    latest.sources[-1].stale = False
    store.record(latest, START + timedelta(hours=2))
    assert store.read(ChangeQuery()).items[0].observed_at == START + timedelta(hours=2)
