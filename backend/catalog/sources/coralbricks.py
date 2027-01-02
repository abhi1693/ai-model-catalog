"""Public pay-as-you-go prices, excluding private endpoints and router comparisons."""

from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Rate
from .documents.tables import tier, variant
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing, tokens
from .references import Object, document, record, rows, text

URL = "https://www.coralbricks.ai/api/public/models"
AMOUNTS = ("inputPerM", "outputPerM", "cacheReadPerM")


def prices(row: Object) -> tuple[Decimal, Decimal, CacheCost]:
    incoming, outgoing, cached = (decimal(row[k]) for k in AMOUNTS)
    return incoming, outgoing, CacheCost(read=cached)


def flex_prices(row: Object) -> tuple[Decimal, Decimal, CacheCost]:
    flex = record(row["flex"])
    discount = flex["discountBps"]
    if (
        flex.keys() != {*AMOUNTS, "discountBps"}
        or type(discount) is not int
        or not 0 <= discount <= 10000
        or any(
            decimal(flex[k]) * 10000 != decimal(row[k]) * (10000 - discount)
            for k in AMOUNTS
        )
    ):
        raise ValueError("Inconsistent CoralBricks Flex prices")
    return prices(flex)


def audio_rate(row: Object, speech: bool) -> Rate:
    if (
        row["unit"] != ("per_1m_chars" if speech else "per_1m_sec")
        or decimal(row["outputPerM"])
        or decimal(row["cacheReadPerM"])
    ):
        raise ValueError("Unrecognized CoralBricks audio charges")
    return Rate(
        modality="text" if speech else "audio",
        direction="input",
        unit="character" if speech else "second",
        quantity=MILLION,
        price=decimal(row["inputPerM"]),
    )


def apply_flex(row: Object, offers: dict[str, Object], rates: list[Rate]) -> None:
    key = text(row["slug"])
    # Responses Flex routes Standard and Fast to the same family's Value
    # offering. Other variants can share a base model but not a Flex price.
    family = key.removesuffix("-fast").removesuffix("-value")
    value = offers.get(family + "-value")
    if value is not None and "flex" in value:
        if (
            row["type"] != "chat"
            or value["type"] != "chat"
            or text(value["baseModel"]) != row["baseModel"]
        ):
            raise ValueError("Conflicting CoralBricks Flex family")
        variant(rates, tier("flex"), *flex_prices(value))


def model(row: Object, offers: dict[str, Object]) -> Offering:
    key, kind = text(row["slug"]), text(row["type"])
    charges = {name for name in row if name.endswith("PerM")}
    if charges != {*AMOUNTS, "cacheWritePerM"} or row.get("currency", "USD") != "USD":
        raise ValueError("Unknown CoralBricks price components")
    if decimal(row["cacheWritePerM"]) != 0:
        raise ValueError("Unexpected CoralBricks cache surcharge")
    if kind in ("speech", "transcription"):
        speech = kind == "speech"
        rates = [audio_rate(row, speech)]
        inputs, outputs = (["text"], ["audio"]) if speech else (["audio"], ["text"])
    elif kind in ("chat", "decision") and "unit" not in row:
        rates = tokens(*prices(row))
        inputs, outputs = ["text"], ["decision" if kind == "decision" else "text"]
        apply_flex(row, offers, rates)
    else:
        raise ValueError("Unknown CoralBricks billing unit")
    return listing(
        "coralbricks",
        "CoralBricks",
        URL,
        key,
        rates,
        name=text(row["name"]),
        kind=kind,
        inputs=inputs,
        outputs=outputs,
    )


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    if payload.keys() != {"source", "models"} or payload["source"] != "dynamodb":
        raise ValueError("Expected the live CoralBricks catalog")
    offers: dict[str, Object] = {}
    for row in rows(payload["models"]):
        public = record(row["products"])["tokenApi"]
        if not isinstance(public, bool):
            raise TypeError("Unknown CoralBricks product")
        if not public:
            continue
        key = text(row["slug"])
        if key in offers or "flex" in row and not key.endswith("-value"):
            raise ValueError("Ambiguous CoralBricks offering")
        offers[key] = row
    return [model(row, offers) for row in offers.values()]


feed = ProviderFeed(
    "coralbricks",
    "CoralBricks pricing",
    URL,
    parse,
    pricing_only=True,
    allow_directory_prices=False,
)
