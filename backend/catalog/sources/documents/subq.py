"""SubQ pay-as-you-go prices, including the published UTC promotion boundary."""

import re
from datetime import datetime
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Condition, Multiplier, Rate
from ..feeds import ProviderFeed
from ..listings import MILLION, listing, tokens
from .tables import pair, starting_at, usd

URL = "https://subq.ai/pricing"
# Only these versioned API IDs are covered by the two price cards.
SAVANT = ("subq-savant-1.4", "subq-savant-1.5")
SNAP = "subq-snap-1.3"


def promotion(section: str) -> list[Multiplier]:
    if "data-promo" not in section and "% off" not in section:
        return []
    (deadline,) = set(re.findall(r'data-promo-end="([^"]+)"', section))
    (off,) = re.findall(r">([1-9][0-9]?)% off<", section)
    # SubQ announced the launch discount on December 21. The price page
    # lists both amounts even after its client hides the expired offer.
    when: Condition = {
        "date": {"gte": "2026-12-21"},
        "not": starting_at(datetime.fromisoformat(deadline)),
    }
    return [Multiplier(when=when, factor=1 - Decimal(off) / 100)]


def amount(cell: str, rules: list[Multiplier]) -> Decimal:
    text = re.sub(r"<[^<>]+>", "", cell).strip().removesuffix(" per 1M tokens")
    if not rules:
        return usd(text)
    prices = re.fullmatch(r"Was (\$[0-9.]+), now (\$[0-9.]+)(\$[0-9.]+)", text)
    if not prices or cell.count("data-promo-end=") != 2:
        raise ValueError("Missing SubQ promotion prices")
    base, sale, restored = map(usd, prices.groups())
    factor = rules[0].factor
    if not isinstance(factor, Decimal) or base != restored or base * factor != sale:
        raise ValueError("Inconsistent SubQ promotion prices")
    return base


def card(section: str, name: str, fields: set[str]) -> dict[str, str]:
    (block,) = [
        part
        for part in section.split("<h3")
        if re.sub(r"<[^<>]+>", "", part.partition(">")[2].partition("</h3>")[0]).split()
        == ["SubQ", name]
    ]
    heading, data = block.split("<dl>")
    rows, _ = data.split("</dl>")
    prices = {}
    for row in rows.split("<dt>")[1:]:
        label, cell = row.split(" tokens</dt><dd>")
        price, _ = cell.split("</dd>")
        if label in prices:
            raise ValueError("Repeated SubQ price")
        prices[label] = price
    if "Per 1M tokens" not in heading or prices.keys() != fields:
        raise ValueError("Unexpected SubQ billing unit or token rows")
    return prices


def parse(body: bytes) -> list[Offering]:
    page = body.decode()
    if "Prices in USD" not in page:
        raise ValueError("Missing SubQ currency")
    _, payg = page.split('id="pr-list-title">Pay as you go</h2>')
    section = payg.split("</section>")[0]
    rules = promotion(section)
    chat = card(section, "Savant", {"Input", "Output", "Cached input"})
    decision = card(section, "Snap", {"Text input", "Image input", "Output"})
    if decision["Output"] != "Free":
        raise ValueError("Unrecognized SubQ decision price")
    rates = pair(
        amount(chat["Input"], rules),
        amount(chat["Output"], rules),
        CacheCost(read=amount(chat["Cached input"], rules)),
        reasoning=True,
    )
    image = Rate(
        modality="image",
        direction="input",
        quantity=MILLION,
        price=amount(decision["Image input"], rules),
    )
    return [
        *(
            listing(
                "subq",
                "SubQ",
                URL,
                key,
                rates,
                name="SubQ Savant " + key.rsplit("-", 1)[1],
                status="preview",
                multipliers=rules,
            )
            for key in SAVANT
        ),
        listing(
            "subq",
            "SubQ",
            URL,
            SNAP,
            [*tokens(amount(decision["Text input"], rules), Decimal(0)), image],
            name="SubQ Snap 1.3",
            kind="decision",
            inputs=["text", "image"],
            outputs=["decision"],
            multipliers=rules,
        ),
    ]


feed = ProviderFeed(
    "subq", "SubQ pricing", URL, parse, pricing_only=True, allow_directory_prices=False
)
