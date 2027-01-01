"""Split a validated catalog into relational rows and reconstruct the same public records."""

from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256

from pydantic import TypeAdapter

from ..schemas.catalog import (
    Catalog,
    ModelMetadata,
    Offering,
    ProviderChecks,
    ProviderInfo,
    ReplacementInfo,
    Source,
)
from ..schemas.pricing import Rate, Tariff

type Row = dict[str, object]
type Key = tuple[str, str]
type Identity = tuple[str | None, str | None, str | None]

# The remainder holds provider-specific fields such as SDK options, tiers and conditions.
OFFER_FIELDS = {
    "provider",
    "upstream_id",
    "name",
    "status",
    "access",
    "model_type",
    "family",
    "context",
    "input_limit",
    "output_limit",
    "open_weights",
    "has_rates",
    "inputs",
    "outputs",
    "capabilities",
    "parameters",
    "source",
    "metadata_source",
    "price_source",
    "notice_source",
    "retirement",
    "replacements",
}
PROFILE_FIELDS = {"name", "description", "family", "type", "open_weights", "license"}
RATE_FIELDS = {"modality", "direction", "unit", "quantity", "price"}


def text_value(value: object) -> str:
    """Do not turn a missing or malformed database identifier into a new one."""
    if not isinstance(value, str):
        raise TypeError("Expected a text column in the catalog")
    return value


def identity(model: Offering) -> Identity:
    if model.canonical_id:
        return model.canonical_id, None, None
    return None, model.provider, model.upstream_id


def providers(catalog: Catalog) -> list[Row]:
    profiles: dict[str, Row] = {}
    for index, (key, info) in enumerate(catalog.provider_info.items()):
        profile: Row = info.model_dump(exclude={"icon_key"})
        profile["position"] = index
        profiles[key] = profile
    for model in catalog.models:
        if model.provider not in profiles:
            profiles[model.provider] = {
                "id": model.provider,
                "name": model.provider_name,
                "doc": None,
                "env": [],
                "source_id": None,
                "position": None,
            }
    for key, _ in catalog.removed_notices:
        if key not in profiles:
            profiles[key] = {
                "id": key,
                "name": key,
                "doc": None,
                "env": [],
                "source_id": None,
                "position": None,
            }
    return list(profiles.values())


def model_row(key: Identity, data: ModelMetadata | None, index: int | None) -> Row:
    url = data.source_url if data else None
    encoded = data.model_dump_json(exclude_defaults=True) if data else ""
    fields = (
        data.model_dump(include=PROFILE_FIELDS)
        if data
        else dict.fromkeys(PROFILE_FIELDS)
    )
    return {
        "canonical_id": key[0],
        "local_provider": key[1],
        "local_upstream_id": key[2],
        "position": index,
        "source_url": url,
        "model_type": fields.pop("type"),
        "digest": sha256(f"{index}:{url}:{encoded}".encode()).digest(),
        "attributes": (
            data.model_dump(
                mode="json", exclude=PROFILE_FIELDS | {"id"}, exclude_defaults=True
            )
            if data
            else {}
        ),
        **fields,
    }


def models(catalog: Catalog) -> dict[Identity, Row]:
    rows: dict[Identity, Row] = {}
    for index, (canonical, meta) in enumerate(catalog.metadata.items()):
        rows[canonical, None, None] = model_row((canonical, None, None), meta, index)
    for model in catalog.models:
        key = identity(model)
        if key not in rows:
            rows[key] = model_row(key, None, None)
    return rows


def tariff_fields(tariff: Tariff) -> Row:
    return tariff.model_dump(mode="json", exclude={"rates"}, exclude_defaults=True)


def rate_row(key: Row, index: int, rate: Rate) -> Row:
    return {
        **key,
        "position": index,
        **rate.model_dump(include=RATE_FIELDS),
        "attributes": rate.model_dump(
            mode="json", exclude=RATE_FIELDS, exclude_defaults=True
        ),
    }


@dataclass
class Offers:
    listings: list[Row]
    rates: list[Row]
    routes: list[Row]
    route_rates: list[Row]
    moves: dict[Key, int] = field(default_factory=dict)


def changed_offers(
    catalog: Catalog,
    names: dict[str, str],
    model_ids: dict[Identity, int],
    previous: dict[Key, tuple[int, bytes, int]],
) -> Offers:
    result = Offers([], [], [], [])
    for index, model in enumerate(catalog.models):
        model_id = model_ids[identity(model)]
        # A profile rename can change whether a listing inherits the directory
        # name even when the direct feed has not changed at all.
        inherits_name = names[model.provider] == model.provider_name
        fingerprint = sha256(model.model_dump_json(exclude_defaults=True).encode())
        if not inherits_name:
            fingerprint.update(b"\0explicit-name")
        digest = fingerprint.digest()
        key = model.provider, model.upstream_id
        prior = previous.pop(key, None)
        if prior and prior[1:] == (digest, model_id):
            if prior[0] != index:
                result.moves[key] = index
            continue
        extras = model.model_dump(
            mode="json",
            exclude_defaults=True,
            exclude=OFFER_FIELDS
            | {
                "provider_name",
                "provider_icon_key",
                "canonical_id",
                "prices",
                "tariff",
                "routes",
            },
        )
        if model.prices:
            extras["prices"] = model.prices.model_dump(
                mode="json", exclude={"input", "output"}, exclude_defaults=True
            )
        fields: Row = {"provider": model.provider, "upstream_id": model.upstream_id}
        if model.tariff:
            extras["tariff"] = tariff_fields(model.tariff)
            result.rates.extend(
                rate_row(fields, i, rate) for i, rate in enumerate(model.tariff.rates)
            )
        for i, route in enumerate(model.routes):
            result.routes.append(
                {
                    **fields,
                    "position": i,
                    "route_id": route.id,
                    "region": route.region,
                    "source": route.source,
                    "skus": route.skus,
                    "context": route.context,
                    "output_limit": route.output_limit,
                    "tariff": tariff_fields(route.tariff) if route.tariff else None,
                }
            )
            if route.tariff:
                route_key: Row = {**fields, "route_position": i}
                result.route_rates.extend(
                    rate_row(route_key, j, rate)
                    for j, rate in enumerate(route.tariff.rates)
                )
        result.listings.append(
            {
                **model.model_dump(include=OFFER_FIELDS),
                "model_id": model_id,
                "digest": digest,
                "position": index,
                "provider_name": None if inherits_name else model.provider_name,
                "input_price": model.prices.input if model.prices else None,
                "output_price": model.prices.output if model.prices else None,
                "attributes": extras,
            }
        )
    return result


CHECKS = TypeAdapter(ProviderChecks)


def source_rows(catalog: Catalog) -> list[Row]:
    rows: list[Row] = []
    for position, source in enumerate(catalog.sources):
        row: Row = {
            **source.model_dump(),
            "published_on": source.published_on,
            "position": position,
        }
        # Full publications use the column default. Partial publications need
        # the same explicit columns for every source in the COPY batch.
        if catalog.provider_checks:
            row["provider_checks"] = CHECKS.dump_python(
                catalog.provider_checks.get(source.name, {}), mode="json"
            )
        rows.append(row)
    return rows


def notices(catalog: Catalog) -> list[Row]:
    rows: list[Row] = []
    for info in catalog.removed_notices.values():
        row: Row = info.model_dump(exclude={"sources"})
        row.update(
            sources=[s.model_dump(mode="json") for s in info.sources],
            notice_last_seen=info.notice_last_seen,
            notice_retained=info.notice_retained,
        )
        rows.append(row)
    return rows


def expand(row: Row) -> Row:
    attributes = row.pop("attributes")
    assert isinstance(attributes, dict)
    return {**attributes, **row}


def decode_rates(rows: list[Row]) -> dict[tuple[str, str, object], list[Row]]:
    rates: dict[tuple[str, str, object], list[Row]] = defaultdict(list)
    for row in rows:
        key = (
            text_value(row.pop("provider")),
            text_value(row.pop("upstream_id")),
            row.pop("route_position", None),
        )
        row.pop("position")
        rates[key].append(expand(row))
    return rates


def decode_offers(
    offers: Offers, providers_by_id: dict[str, Row], canonical_ids: dict[int, object]
) -> list[Offering]:
    rates = decode_rates(offers.rates)
    regional = decode_rates(offers.route_rates)
    routes: dict[Key, list[Row]] = defaultdict(list)
    for row in offers.routes:
        provider, upstream = (
            text_value(row.pop("provider")),
            text_value(row.pop("upstream_id")),
        )
        position = row.pop("position")
        row["id"] = row.pop("route_id")
        tariff = row["tariff"]
        if isinstance(tariff, dict):
            tariff["rates"] = regional[provider, upstream, position]
        routes[provider, upstream].append(row)
    models_out = []
    for row in offers.listings:
        provider, upstream = text_value(row["provider"]), text_value(row["upstream_id"])
        info = providers_by_id[provider]
        model_id = row.pop("model_id")
        assert isinstance(model_id, int)
        row["canonical_id"] = canonical_ids[model_id]
        row["provider_name"] = row["provider_name"] or info["name"]
        row["provider_icon_key"] = info["icon_key"]
        row["routes"] = routes.get((provider, upstream), [])
        row.pop("position")
        row.pop("digest")
        data = expand(row)
        incoming, outgoing = data.pop("input_price"), data.pop("output_price")
        if incoming is not None:
            prices = data.setdefault("prices", {})
            assert isinstance(prices, dict)
            prices.update(input=incoming, output=outgoing)
        tariff = data.get("tariff")
        if isinstance(tariff, dict):
            tariff["rates"] = rates[provider, upstream, None]
        models_out.append(Offering.model_validate(data))
    return models_out


def decode(
    profiles: list[Row],
    lab_rows: list[Row],
    offers: Offers,
    sources: list[Row],
    removed: list[Row],
) -> Catalog:
    metadata: dict[str, ModelMetadata] = {}
    canonical_ids: dict[int, object] = {}
    for row in lab_rows:
        model_id = row.pop("id")
        assert isinstance(model_id, int)
        canonical_ids[model_id] = row["canonical_id"]
        if row.pop("position") is None:
            continue
        row["id"] = row.pop("canonical_id")
        row["type"] = row.pop("model_type")
        url = row.pop("source_url")
        for column in ("local_provider", "local_upstream_id", "digest"):
            row.pop(column)
        model = ModelMetadata.model_validate(expand(row))
        model.source_url = text_value(url) if url is not None else None
        metadata[model.id] = model
    by_id = {text_value(row["id"]): row for row in profiles}
    info = {
        key: ProviderInfo.model_validate(row)
        for key, row in by_id.items()
        if row.pop("position") is not None
    }
    checks: dict[str, ProviderChecks] = {}
    feeds = []
    for source in sources:
        source.pop("position")
        saved = source.pop("provider_checks", None)
        feed = Source.model_validate(source)
        feeds.append(feed)
        if saved:
            checks[feed.name] = CHECKS.validate_python(saved)
    notices_by_id = {}
    for notice in removed:
        replacement = ReplacementInfo.model_validate(notice)
        notices_by_id[replacement.provider, replacement.upstream_id] = replacement
    catalog = Catalog(
        sources=feeds,
        provider_info=info,
        metadata=metadata,
        models=decode_offers(offers, by_id, canonical_ids),
        removed_notices=notices_by_id,
    )
    catalog.provider_checks.update(checks)
    return catalog
