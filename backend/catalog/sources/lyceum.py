"""Lyceum public serverless USD prices, including automatic overnight discounts."""

from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost, Multiplier, Rate
from .documents.tables import pair
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing, tokens
from .references import Object, document, record, rows, text

URL = "https://mcp.lyceum.technology/prices"
PROVIDER = "lyceum"
NAME = "Lyceum"
ROUTERS = {"lyceum/router", "lyceum/simple", "lyceum/complex", "lyceum/reasoning"}
DECISIONS = {"cloudflare/clef", "cloudflare/clef-flash"}
EMBED = "qwen/qwen3-embedding-8b"


def charges(row: Object) -> tuple[Decimal, Decimal, Decimal]:
    prices = record(row["usd"])
    if prices.keys() != {"input", "cached", "output"}:
        raise ValueError("Incomplete Lyceum rates")
    return (
        decimal(prices["input"]),
        decimal(prices["cached"]),
        decimal(prices["output"]),
    )


def overnight(policy: Object) -> Multiplier:
    if (
        text(policy["hours"]).split(",")[0] != "22:00 to 06:00 CET"
        or policy["discount"] != "50% off input, cached input and output"
        or "applies automatically to every account" not in text(policy["how"])
    ):
        raise ValueError("Unexpected Lyceum off-peak terms")
    # The publisher states CET (UTC+01:00). The interval crosses midnight.
    return Multiplier.text(
        when={"any": [{"utc_hours": {"gte": "21:00"}}, {"utc_hours": {"lt": "05:00"}}]},
        factor=Decimal("0.5"),
    )


def input_only(row: Object, key: str, name: str) -> Offering:
    incoming, cached, outgoing = charges(row)
    if (
        outgoing
        or cached != incoming
        or row["off_peak"] is not None
        or not text(row["note"]).endswith("Billed on input only.")
    ):
        raise ValueError("Unexpected Lyceum input-only pricing")
    if key == EMBED:
        kind = "embedding"
        rates = [
            Rate(modality="text", direction="input", quantity=MILLION, price=incoming)
        ]
    else:
        # Decision models return probabilities. The published output rate is zero.
        kind = "decision"
        rates = tokens(incoming, outgoing)
    return listing(
        PROVIDER,
        NAME,
        URL,
        key,
        rates,
        name=name,
        kind=kind,
        inputs=["text"],
        outputs=[kind],
    )


def model(row: Object, discount: Multiplier) -> Offering:
    key, name = text(row["id"]), text(row["name"])
    # The model library bills these aliases as whichever model handles the
    # request. The example price in the feed is not a fixed rate.
    if key in ROUTERS:
        router = listing(PROVIDER, NAME, URL, key, [], name=name)
        router.pricing_status = "variable"
        router.price_source = URL
        return router
    if "billed_as" in row and (
        not key.endswith("-instant") or row["billed_as"] != key.removesuffix("-instant")
    ):
        raise ValueError("Unrecognized Lyceum routing alias")
    if key in DECISIONS or key == EMBED:
        return input_only(row, key, name)
    if row.get("note"):
        raise ValueError("Unrecognized Lyceum billing note")
    prices = charges(row)
    incoming, cached, outgoing = prices
    modifiers = []
    if row["off_peak"] is not None:
        reduced = charges(record(row["off_peak"]))
        if any(lo * 2 != hi for lo, hi in zip(reduced, prices, strict=True)):
            raise ValueError("Lyceum overnight prices disagree with discount")
        modifiers.append(discount)
    # Serverless inference counts reasoning traces as output tokens.
    return listing(
        PROVIDER,
        NAME,
        URL,
        key,
        pair(incoming, outgoing, CacheCost(read=cached), reasoning=True),
        name=name,
        multipliers=modifiers,
    )


def parse(body: bytes) -> list[Offering]:
    data = document(body)
    discount = overnight(record(data["off_peak"]))
    return [model(row, discount) for row in rows(data["models_per_million_tokens"])]


# Context lengths in the public list are rounded (e.g. "1M"). Keep the
# exact directory metadata when a model already exists.
feed = ProviderFeed(
    PROVIDER,
    "Lyceum prices",
    URL,
    parse,
    pricing_only=True,
    allow_directory_prices=False,
)
