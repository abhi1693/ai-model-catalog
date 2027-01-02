"""SambaCloud publishes USD per token in its public model list."""

from ..schemas.catalog import Offering
from ..schemas.pricing import CacheCost
from .amounts import per_million
from .feeds import ProviderFeed
from .listings import listing, tokens
from .references import Object, document, record, rows, text

URL = "https://api.sambanova.ai/v1/models"
BASE = {"prompt", "completion"}
CACHED = BASE | {"input_cache_read", "input_cache_write"}


def model(row: Object) -> Offering:
    prices = record(row["pricing"])
    if row["object"] != "model" or prices.keys() not in (BASE, CACHED):
        raise ValueError("Unrecognized SambaCloud token charges")
    cache = None
    if "input_cache_read" in prices:
        # Zero is the surcharge for populating the automatic cache. Those
        # tokens still cost the ordinary prompt price on a cache miss.
        if per_million(prices["input_cache_write"]) != 0:
            raise ValueError("Unexpected SambaCloud cache write surcharge")
        cache = CacheCost(read=per_million(prices["input_cache_read"]))
    return listing(
        "sambanova",
        "SambaNova",
        URL,
        text(row["id"]),
        tokens(per_million(prices["prompt"]), per_million(prices["completion"]), cache),
    )


def parse(body: bytes) -> list[Offering]:
    payload = document(body)
    if payload["object"] != "list" or payload.keys() != {"object", "data"}:
        raise ValueError("Expected a complete SambaCloud model list")
    return [model(row) for row in rows(payload["data"])]


# The advertised context windows disagree between the API and the model
# guide. Use only the prices, which match the published SambaCloud plan.
feed = ProviderFeed(
    "sambanova",
    "SambaNova pricing",
    URL,
    parse,
    pricing_only=True,
    allow_directory_prices=False,
)
