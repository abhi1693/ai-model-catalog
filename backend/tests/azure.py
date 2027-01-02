"""Synthetic Azure Retail Prices results. Product IDs distinguish SKU families."""

import json
from typing import TypedDict

BASE = "Azure OpenAI"
FIVE = "Azure OpenAI GPT5"
EMBED = "Azure OpenAI Embedding"


class Page(TypedDict):
    BillingCurrency: str
    CustomerEntityType: str
    NextPageLink: str | None
    Count: int
    Items: list[dict[str, object]]


def page() -> Page:
    items: list[dict[str, object]] = []

    def add(product: str, sku: str, price: str, unit: str = "1M") -> None:
        pid = {BASE: "DZH318Z0HHG7", FIVE: "DZH318Z0T9WD", EMBED: "DZH318XZPC51"}[
            product
        ]
        items.append(
            {
                "armRegionName": "eastus2",
                "currencyCode": "USD",
                "type": "Consumption",
                "tierMinimumUnits": 0,
                "serviceName": "Foundry Models",
                "skuName": sku,
                "skuId": f"{pid}/{len(items):04X}",
                "productName": product,
                "productId": pid,
                "meterName": sku + (" Tokens" if unit == "1K" else " 1M Tokens"),
                "unitOfMeasure": unit,
                "retailPrice": price,
                "unitPrice": price,
                "effectiveStartDate": "2026-10-01T00:00:00Z",
            }
        )

    for label, price in [
        ("Inp", "0.0004"),
        ("cached Inp", "0.0001"),
        ("Outp", "0.0016"),
        ("Batch Inp", "0.0002"),
        ("Batch Outp", "0.0008"),
    ]:
        add(BASE, "gpt 4.1 mini " + label + " glbl", price, "1K")
    for label, price in [
        ("Inp", "0.00044"),
        ("cached Inp", "0.00011"),
        ("Outp", "0.00176"),
    ]:
        add(BASE, "gpt 4.1 mini " + label + " regnl", price, "1K")
    for suffix, price in [
        ("inp", "0.00125"),
        ("ccchd-inp", "0.000125"),
        ("out", "0.01"),
    ]:
        add(FIVE, "gpt-5-codex-" + suffix + "-glbl", price, "1K")
    for label, price in [
        ("Inpt", "0.25"),
        ("cchd Inpt", "0.025"),
        ("outpt", "2"),
        ("Batch Inpt", "0.125"),
        ("Batch Inpt cchd", "0.0125"),
        ("Batch outpt", "1"),
    ]:
        add(FIVE, "GPT 5 Mini " + label + " Glbl", price)
    for label, price in [("inp", "0.015"), ("out", "0.12")]:
        add(FIVE, "gpt 5 pro " + label + " glbl", price, "1K")
    for name, scope, inp, cache, out in (
        ("5.4", "Gl", "2.5", "0.25", "15"),
        ("5.4 longco", "Gl", "5", "0.5", "22.5"),
        ("5.4 Batch", "Gl", "1.25", "0.13", "7.5"),
        ("5.4 longco batch", "Gl", "2.5", "0.25", "11.25"),
        ("5.4 pp", "Gl", "5", "0.50", "30"),
        ("5.4", "Dz", "2.75", "0.275", "16.5"),
        ("5.4 longco", "Dz", "5.5", "0.55", "24.75"),
        ("5.4 Batch", "Dz", "1.375", "0.143", "8.25"),
        ("5.4 longco batch", "Dz", "2.75", "0.275", "12.375"),
    ):
        for field, price in [("inp", inp), ("cd inp", cache), ("opt", out)]:
            add(FIVE, f"{name} {field} {scope}", price)
    add(BASE, "text-embedding-3-small-glbl", "0.00002", "1K")
    add(EMBED, "text embedding 3 small DZ", "0.000022", "1K")
    add(BASE, "text-embedding-3-small-regional", "0.000023", "1K")
    add(BASE, "text-embedding-3-large-grader", "42", "1K")
    add(BASE, "gpt-4.1-mini-ft input global", "42", "1K")
    add(FIVE, "GPT 5.1 chat inp Gl", "42")
    return Page(
        BillingCurrency="USD",
        CustomerEntityType="Retail",
        Count=len(items),
        NextPageLink=None,
        Items=items,
    )


def encode(payload: Page) -> bytes:
    return json.dumps(payload).encode()
