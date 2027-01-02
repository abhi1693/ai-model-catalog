"""Common AWS Price List records and flat on-demand USD charges."""

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import NotRequired, TypedDict

from .listings import decimal


class PriceDimension(TypedDict):
    unit: str
    beginRange: str
    endRange: str
    appliesTo: NotRequired[list[str]]
    pricePerUnit: dict[str, str]


class Term(TypedDict):
    sku: str
    effectiveDate: str
    priceDimensions: dict[str, PriceDimension]


class Product(TypedDict):
    sku: str
    attributes: dict[str, str]


class RegionalOffer(TypedDict):
    offerCode: str
    products: dict[str, Product]
    terms: dict[str, dict[str, dict[str, Term]]]


def on_demand(
    data: RegionalOffer, sku: str, scales: Mapping[str, int]
) -> tuple[Decimal, date]:
    (term,) = data["terms"]["OnDemand"][sku].values()
    (dimension,) = term["priceDimensions"].values()
    if (
        term["sku"] != sku
        or dimension["unit"] not in scales
        or dimension["beginRange"] != "0"
        or dimension["endRange"] != "Inf"
        or dimension.get("appliesTo")
    ):
        raise ValueError("Ambiguous AWS on-demand price dimension")
    return (
        decimal(dimension["pricePerUnit"]["USD"]) * scales[dimension["unit"]],
        datetime.fromisoformat(term["effectiveDate"]).date(),
    )
