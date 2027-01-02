"""Public OpenInfer pricing, using the same slugs as the console."""

from decimal import Decimal

from ..schemas.catalog import Offering
from ..schemas.pricing import Rate
from .cache import PublicQuery
from .feeds import ProviderFeed
from .listings import MILLION, decimal, listing, tokens
from .references import Object, document, record, rows, text

PROVIDER = "openinfer"
URL = "https://console.openinfer.ai/models"
ENDPOINT = "https://api.openinfer.ai/api/graphql"
# Public provider selector sent by the signed-out Models page. No project,
# account or inference key is involved in this query.
PRICING = PublicQuery(
    ENDPOINT,
    "query PublicPricing { publicPricing { slug name type contextLength "
    "prices { sku unitPrice unitSize currency } } }",
    (("X-OpenInfer-Provider", "org_ca06364291e2575578ae772312506b0c"),),
)


def amounts(prices: list[Object], *, image: bool) -> dict[str, Decimal]:
    result: dict[str, Decimal] = {}
    expected = {"image"} if image else {"prompt", "completion"}
    for line in prices:
        sku = text(line["sku"])
        size = line["unitSize"]
        if (
            sku not in expected
            or sku in result
            or line["currency"] != "USD"
            or type(size) is not int
            or size not in ((1,) if image else (1, 1000, MILLION))
        ):
            raise ValueError("Unexpected OpenInfer price unit")
        scale = 1 if image else MILLION // size
        result[sku] = decimal(line["unitPrice"]) * scale
    if result.keys() != expected:
        raise ValueError("Missing OpenInfer price")
    return result


def model(row: Object) -> Offering:
    kind, context = row["type"], row["contextLength"]
    if (
        kind not in ("text_gen", "image_gen")
        or type(context) is not int
        or context <= 0
    ):
        raise ValueError("Invalid OpenInfer type or context")
    image = kind == "image_gen"
    prices = amounts(rows(row["prices"]), image=image)
    if image:
        rates = [
            Rate(
                modality="image",
                direction="output",
                unit="image",
                quantity=1,
                price=prices["image"],
            )
        ]
    else:
        rates = tokens(prices["prompt"], prices["completion"])
    return listing(
        PROVIDER,
        "OpenInfer",
        URL,
        text(row["slug"]),
        rates,
        name=text(row["name"]),
        kind="image" if image else "chat",
        context=context,
        inputs=["text"],
        outputs=["image" if image else "text"],
    )


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    # GraphQL can return partial data together with errors under HTTP 200.
    if payload.get("errors"):
        raise ValueError("Incomplete OpenInfer pricing result")
    models = rows(record(payload["data"])["publicPricing"])
    items = [model(row) for row in models]
    if not items or len({m.upstream_id for m in items}) != len(items):
        raise ValueError("Empty or duplicate OpenInfer slugs")
    return items


feed = ProviderFeed(PROVIDER, "OpenInfer pricing", URL, parse, query=PRICING)
