"""Published Agent API charges, isolated from Sonar and Orchestrator."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import Multiplier, Rate
from ...schemas.snapshots import Notice
from ..feeds import ProviderFeed
from ..listings import listing
from .perplexity_rates import (
    NUMBER,
    band,
    expire_promotions,
    identity,
    read_rate,
    sunsets,
    token_rates,
)
from .perplexity_specialists import NAME, PROVIDER, URL, specialists, standard_search
from .tables import tables, tier

WRITE = r"Cache write (\$/1M)"
BASE = ["Model", r"Input (\$/1M)", r"Output (\$/1M)", r"Cache read (\$/1M)"]
TAIL = ["Service tiers", "Docs"]
LABS = {
    "Anthropic": "anthropic",
    "OpenAI": "openai",
    "Google": "google",
    "xAI": "xai",
    "Z.AI": "perplexity",
    "DeepSeek": "perplexity",
    "Moonshot AI": "perplexity",
    "NVIDIA": "perplexity",
    "Perplexity": "perplexity",
}


def page(text: str, path: str) -> str:
    _, section = text.split(f"Source: https://docs.perplexity.ai/docs/{path}\n")
    return section.split("\n# ", 1)[0]


def factors(page_text: str) -> dict[str, Decimal]:
    match = re.search(
        rf"multiply them by ({NUMBER}) for `flex`, or multiply them by ({NUMBER}) for `priority`\. The API accepts `fast` as an alias for `priority`\.",
        page_text,
    )
    if not match:
        raise ValueError("Unexpected Perplexity service tiers")
    return {"flex": Decimal(match[1]), "priority": Decimal(match[2])}


def tiers(cell: str, prices: dict[str, Decimal]) -> list[Multiplier]:
    if cell == "—":
        return []
    flex = Multiplier.text(when=tier("flex"), factor=prices["flex"])
    if cell == "`flex`":
        return [flex]
    tiers_list = "`fast`, `flex`, `priority`"
    if not cell.startswith(tiers_list):
        raise ValueError("Unexpected Agent tier selection")
    exception = cell.removeprefix(tiers_list)
    if exception not in {
        "",
        " Flex requests return HTTP 400.",
        " Fast and Priority requests use default processing and rates.",
    }:
        raise ValueError("Unknown Agent tier exception")
    priority = Multiplier.text(
        when={"service_tier": {"in": ["fast", "priority"]}},
        factor=Decimal(1) if exception.startswith(" Fast") else prices["priority"],
    )
    return [priority] if exception.startswith(" Flex") else [priority, flex]


def chat(
    title: str, row: list[str], search: Rate, prices: dict[str, Decimal]
) -> Offering:
    code, price, output, hits, *writes, modes, _ = row
    key = identity(code)
    if not key.startswith(LABS[title] + "/"):
        raise ValueError("Unexpected Agent model namespace")
    incoming = band(price)
    # A missing write column or an em dash explicitly means regular input.
    write = band(writes[0]) if writes and writes[0] != "—" else incoming
    rates = token_rates(
        incoming,
        band(output),
        read_rate(hits, incoming),
        write,
        reasoning=title in {"Google", "Moonshot AI"},
    )
    return listing(
        PROVIDER, NAME, URL, key, [*rates, search], multipliers=tiers(modes, prices)
    )


def chats(text: str, search: Rate) -> list[Offering]:
    price_list, service = text.split("## Service tiers")
    if (
        "no **Cache write** column or shows an em dash, written tokens bill at the input rate"
        not in price_list
    ):
        raise ValueError("Check Agent cache write policy")
    pricing = factors(service)
    section = re.sub(r"^> ?", "", price_list, flags=re.MULTILINE).replace(
        "[tab] ", "### "
    )
    result: list[Offering] = []
    seen = set()
    for title, header, rows in tables(section):
        if title not in LABS or title in seen:
            raise ValueError("Invalid Agent pricing section")
        seen.add(title)
        write = [WRITE] if title in {"Anthropic", "OpenAI", "xAI"} else []
        if header != [*BASE, *write, *TAIL] or any(len(r) != len(header) for r in rows):
            raise ValueError("Unknown Perplexity Agent columns")
        result.extend(chat(title, row, search, pricing) for row in rows)
    if not {"Anthropic", "OpenAI", "Google", "xAI", "Perplexity"} <= seen:
        raise ValueError("Incomplete Perplexity model prices")
    expire_promotions(price_list, result)
    return result


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    pricing = page(text, "getting-started/pricing")
    result = chats(page(text, "agent-api/models"), standard_search(pricing))
    result.extend(specialists(pricing))
    if len(result) != len({m.upstream_id for m in result}):
        raise ValueError("Repeated Perplexity Agent ID")
    return result


def notices(body: bytes, _models: list[Offering]) -> dict[str, Notice | None]:
    return sunsets(page(body.decode(), "agent-api/models"))


feed = ProviderFeed(
    PROVIDER, "Perplexity Agent pricing", URL, parse, pricing_only=True, notices=notices
)
