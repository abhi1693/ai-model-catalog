"""Read only complete, supported billing combinations from the video SKU endpoint."""

from decimal import Decimal

from ..schemas.pricing import Rate, RateOverride, Tariff
from .feeds import RateFeed
from .listings import decimal
from .references import Object, document, record, rows, text

URL = "https://openrouter.ai/api/v1/videos/models"
OUTPUT = "cents_per_second_output"
MINIMUM = "minimum_cents_per_generation"
MODES = {mode: "cents_per_megapixel_second_" + mode for mode in ("precise", "creative")}


def usd(value: object) -> Decimal:
    return decimal(value) / 100


def rate(skus: Object) -> Rate | None:
    if skus.keys() in ({OUTPUT}, {OUTPUT, MINIMUM}):
        price = usd(skus[OUTPUT])
        minimum = None
        if MINIMUM in skus:
            if not price:
                return None
            minimum = usd(skus[MINIMUM]) / price
        return Rate(
            modality="video",
            direction="output",
            unit="second",
            quantity=1,
            price=price,
            minimum=minimum,
        )
    if skus.keys() == set(MODES.values()):
        return Rate(
            modality="video",
            direction="output",
            unit="megapixel_second",
            quantity=1,
            price=usd(skus[MODES["precise"]]),
            require_match=True,
            overrides=[
                RateOverride(when={"mode": {"equals": mode}}, price=usd(skus[key]))
                for mode, key in MODES.items()
            ],
        )
    return None


def parse(body: bytes) -> dict[str, Tariff]:
    tariffs: dict[str, Tariff] = {}
    for entry in rows(document(body)["data"]):
        key = text(entry["id"])
        charge = rate(record(entry.get("pricing_skus", {})))
        if charge is None:
            continue
        if key in tariffs:
            raise ValueError("Duplicate OpenRouter video rate")
        tariffs[key] = Tariff(rates=[charge])
    return tariffs


feed = RateFeed("openrouter", "OpenRouter video", URL, parse)
