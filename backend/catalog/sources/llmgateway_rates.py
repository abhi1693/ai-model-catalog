"""Token prices for a single LLM Gateway mapping, in USD per million."""

from decimal import Decimal

from ..schemas.pricing import CacheCost, CacheRates, Condition, Multiplier, Rate
from ..services.conditions import WEEKDAYS
from .documents.tables import pair, tier, variant
from .listings import MILLION, decimal
from .references import Object, record, rows, text

TOKEN_KEYS = {
    "prompt",
    "completion",
    "input_cache_read",
    "input_cache_read_explicit",
    "input_cache_write",
    "input_cache_write_1h",
}
type Prices = tuple[Decimal, Decimal, CacheCost | None]


def token(row: Object, key: str) -> Decimal:
    return decimal(row[key]) * MILLION


def cache_cost(row: Object) -> CacheCost | None:
    # The mapped response puts "0" in unused optional cache columns even
    # on endpoints without caching. These are not offers of free storage.
    read = token(row, "input_cache_read") if "input_cache_read" in row else None
    write = token(row, "input_cache_write") if "input_cache_write" in row else None
    hour = token(row, "input_cache_write_1h") if "input_cache_write_1h" in row else None
    explicit = None
    if "input_cache_read_explicit" in row:
        explicit = CacheRates(read=token(row, "input_cache_read_explicit"), write=write)
    if hour:
        if not write or explicit:
            raise ValueError("Ambiguous gateway cache retention")
        return CacheCost(read=read or None, write={"5m": write, "1h": hour})
    if read or write or explicit:
        return CacheCost(read=read or None, write=write or None, explicit=explicit)
    return None


def prices(row: Object) -> Prices:
    return token(row, "prompt"), token(row, "completion"), cache_cost(row)


def context_bands(
    rates: list[Rate], price: Object, context: int | None, reasoning: bool
) -> None:
    bands = rows(price["tiers"])
    # The gateway retains this same mapping's base cache column when
    # the band does not specify an override for it.
    defaults = {k: v for k, v in price.items() if k.startswith("input_cache_")}
    if len(bands) < 2 or prices(defaults | bands[0]) != prices(price):
        raise ValueError("Gateway base and first context tier disagree")
    previous = 0
    for i, band in enumerate(bands):
        limit = band["up_to_tokens"]
        if band.keys() - TOKEN_KEYS - {"up_to_tokens", "name"}:
            raise ValueError("Unknown gateway tier charges")
        if limit is None:
            if i != len(bands) - 1:
                raise ValueError("Unbounded intermediate gateway tier")
        elif type(limit) is not int or limit <= previous:
            raise ValueError("Out-of-order gateway tiers")
        if previous:
            variant(
                rates,
                {"context": {"gt": previous}},
                *prices(defaults | band),
                reasoning=reasoning,
            )
        if limit is None:
            return
        previous = limit
    if not context or previous < context:
        raise ValueError("Incomplete gateway context table")


def peak_hours(row: Object) -> Condition:
    hours = row["hours_utc"]
    if not isinstance(hours, list) or not hours:
        raise ValueError("Missing gateway peak hours")
    intervals: list[Condition] = []
    previous = 0
    for window in hours:
        if not isinstance(window, list):
            raise TypeError("Invalid UTC hour range")
        start, end = window
        if (
            type(start) is not int
            or type(end) is not int
            or not previous <= start < end <= 24
        ):
            raise ValueError("Invalid UTC peak interval")
        lower: Condition = {"utc_hours": {"gte": f"{start:02}:00"}}
        if end != 24:
            lower = {"all": [lower, {"utc_hours": {"lt": f"{end:02}:00"}}]}
        intervals.append(lower)
        previous = end
    # Gateway's UTC day numbers run Sunday (0) through Saturday (6).
    days = row.get("off_peak_days_utc", [])
    if not isinstance(days, list) or any(
        type(d) is not int or not 0 <= d <= 6 for d in days
    ):
        raise ValueError("Invalid UTC off-peak day")
    result: Condition = {"any": intervals}
    if days:
        result["utc_days"] = {
            "in": [day for i, day in enumerate(WEEKDAYS) if (i + 1) % 7 not in days]
        }
    return result


def timed_rates(data: object, base: Prices, reasoning: bool) -> list[Rate]:
    schedule = record(data)
    high, low = record(schedule["peak"]), record(schedule["off_peak"])
    if (
        schedule.keys() - {"peak", "off_peak", "hours_utc", "off_peak_days_utc"}
        or high.keys() - TOKEN_KEYS
        or low.keys() - TOKEN_KEYS
        or base not in (prices(low), prices(high))
    ):
        raise ValueError("Unexpected gateway peak charges")
    rates = pair(*prices(low), reasoning=reasoning)
    variant(rates, peak_hours(schedule), *prices(high), reasoning=reasoning)
    return rates


def token_rates(price: Object, context: int | None, reasoning: bool) -> list[Rate]:
    base = prices(price)
    if "peak" in price:
        if "tiers" in price:
            raise ValueError("Combined gateway peak and tier pricing")
        return timed_rates(price["peak"], base, reasoning)
    rates = pair(*base, reasoning=reasoning)
    if "tiers" in price:
        context_bands(rates, price, context, reasoning)
    return rates


def service_tiers(mapping: Object) -> list[Multiplier]:
    # Only token charges scale with the served tier. Flat searches and
    # request charges keep the same price.
    factors: dict[str, Decimal] = {}
    for option in rows(mapping.get("service_tiers", [])):
        name = text(option["id"])
        factor = decimal(option["multiplier"])
        if name not in ("flex", "priority") or name in factors or not factor:
            raise ValueError("Unknown gateway service tier")
        factors[name] = factor
    return [
        Multiplier(when=tier(k), factor={"text": str(v), "audio": str(v)})
        for k, v in sorted(factors.items())
    ]
