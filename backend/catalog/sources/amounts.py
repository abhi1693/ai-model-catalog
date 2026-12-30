from decimal import Decimal, InvalidOperation


def per_million(value: object) -> Decimal:
    if type(value) is bool:
        raise ValueError("Boolean price")
    try:
        return Decimal(str(value)) * 1_000_000
    except InvalidOperation as exc:
        raise ValueError("Invalid price") from exc
