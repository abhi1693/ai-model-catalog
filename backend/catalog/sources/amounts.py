from decimal import Decimal

from ..schemas.pricing import parse_amount


def per_million(value: object) -> Decimal:
    return parse_amount(value, "Invalid price") * 1_000_000
