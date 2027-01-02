"""Global Kimi API prices. China and Kimi Code use separate billing channels."""

import re
from decimal import Decimal
from urllib.parse import quote

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Multiplier, Rate
from ..feeds import ProviderFeed
from ..listings import listing, tokens
from .tables import tier, usd

ROOT = "https://platform.kimi.ai/docs"
URL = ROOT + "/pricing/chat"
# The page's Markdown export omits the cells. Its public documentation API
# returns the source tables. Only consume complete, named pricing sections.
DOCUMENT = (
    ROOT
    + "/.well-known/search?q="
    + quote(
        "K3 Series Models Product Pricing batch inference Web search and fetch capabilities"
    )
)
COLUMNS = ["Model", "Input", "Output", "Cached Input", "5m writes", "1h writes"]


def section(body: str, path: str) -> str:
    location = (
        f"\nSource: {ROOT}/pricing/{path}\nPath: /pricing/{path.partition('#')[0]}\n"
    )
    (match,) = [s for s in body.split("\n## ") if location in s]
    return match.split(location, 1)[1]


def price(value: str) -> Decimal:
    if not value.startswith('"$') or not value.endswith(' / MTok"'):
        raise ValueError("Expected USD per million Kimi tokens")
    return usd(value[1:-1])


def charges(section_text: str, *, batch: bool = False) -> dict[str, list[Decimal]]:
    _, columns = section_text.split("columns={[\n")
    header, rows = columns.split("rows={[\n")
    titles = re.findall(r"^\{ title: (.*?), width:", header, re.MULTILINE)
    if [re.sub(r"<[^>]+>", "", t).strip('"') for t in titles] != COLUMNS:
        raise ValueError("Unknown Kimi price columns")
    table, _ = rows.split("\n]}\n/>")
    result = {}
    for line in table.splitlines():
        if batch and line.startswith('["kimi-k2.'):
            continue
        label, *values = line.removesuffix("],").split(", ")
        match = re.fullmatch(
            r'\[<a href="/guide/[a-z0-9-]+">(kimi-k3[a-z0-9.-]*)</a>', label
        )
        if not match or match[1] in result or len(values) != 5:
            raise ValueError("Invalid Kimi API price row")
        result[match[1]] = [price(v) for v in values]
    return result


def search_fee(body: str) -> Rate:
    (line,) = [
        line
        for line in section(body, "websearch").splitlines()
        if line.startswith('["Responses API (web_search tool)",')
        and "<code>POST /v1/responses</code>" in line
    ]
    (amount,) = re.findall(r'<>\{"\$"\}([0-9.]+) / call</>', line)
    return Rate(
        modality="web_search",
        direction="request",
        unit="search",
        quantity=1000,
        price=usd("$" + amount) * 1000,
    )


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    chat = charges(section(text, "chat#k3-series-models"))
    batch_table = section(text, "batch#product-pricing")
    batch = charges(batch_table, batch=True)
    (percent,) = re.findall(
        r"Batch API inference costs [*]{2}([0-9]{1,2})%[*]{2} of the standard model price",
        batch_table,
    )
    factor = Decimal(percent) / 100
    if (
        "1 MTok = 1,000,000 tokens" not in batch_table
        or not batch
        or not batch.keys() <= chat.keys()
    ):
        raise ValueError("Incomplete Kimi pricing tables")
    search = search_fee(text)
    result = []
    for key, amounts in chat.items():
        incoming, outgoing, read, short, long = amounts
        cache = CacheCost(read=read, write={"5m": short, "1h": long})
        rules = []
        if key in batch:
            if batch[key] != [amount * factor for amount in amounts]:
                raise ValueError(
                    "Kimi Batch rates disagree with the advertised discount"
                )
            rules.append(Multiplier.text(when=tier("batch"), factor=factor))
        result.append(
            listing(
                "moonshotai",
                "Moonshot AI",
                URL,
                key,
                [*tokens(incoming, outgoing, cache), search],
                multipliers=rules,
            )
        )
    return result


feed = ProviderFeed(
    "moonshotai",
    "Kimi API pricing",
    URL,
    parse,
    pricing_only=True,
    document_url=DOCUMENT,
)
