"""Perplexity Orchestrator bills the requested model and served tier."""

import re
from dataclasses import dataclass
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import Multiplier
from ...schemas.snapshots import Notice
from ..feeds import ProviderFeed
from ..listings import listing
from .orchestrator_media import images, videos
from .perplexity_rates import (
    DATE,
    LABS,
    MODEL,
    NUMBER,
    Band,
    band,
    day,
    expire_promotions,
    identity,
    sunsets,
    token_rates,
)
from .tables import tables, tier

PROVIDER = "perplexity-orchestrator"
NAME = "Perplexity Orchestrator"
URL = "https://docs.perplexity.ai/docs/orchestrator/models.md"
HEADER = [
    "Model",
    "Usage tier",
    "Context window",
    "Max output",
    r"Input (\$/1M)",
    r"Output (\$/1M)",
    r"Cache read (\$/1M)",
]
NAMESPACES = {**LABS, "Amazon": "amazon"}


def scaled(amount: Band, factor: Decimal) -> Band:
    return Band(amount.base * factor, amount.extended * factor, amount.above)


@dataclass(frozen=True)
class Writes:
    default: Decimal
    hour: Decimal
    openai: tuple[str, ...]
    amazon: str
    amazon_factor: Decimal

    def charges(self, key: str, price: Band) -> tuple[Band | None, Band | None]:
        if key.startswith("anthropic/"):
            return scaled(price, self.default), scaled(price, self.hour)
        if key == self.amazon:
            return scaled(price, self.amazon_factor), None
        if any(
            key.startswith(code[:-1]) if code.endswith("*") else key == code
            for code in self.openai
        ):
            return scaled(price, self.default), None
        return None, None


def write_terms(terms: str) -> Writes:
    normal = re.search(
        rf"default lifetime are billed once, at ({NUMBER}) times the input rate, on Anthropic models and on ([^\n]+?) models\.",
        terms,
    )
    hour = re.search(
        rf"One-hour cache writes, available on Anthropic models, are billed at ({NUMBER}) times the input rate",
        terms,
    )
    amazon = re.search(
        rf"On `(amazon/[a-z0-9.-]+)`, cache writes are billed at ({NUMBER}) times the input rate",
        terms,
    )
    if (
        not normal
        or not hour
        or not amazon
        or "five minutes on Anthropic models" not in terms
    ):
        raise ValueError("Unknown cache write terms")
    scope = tuple(re.findall(r"`([^`]+)`", normal[2]))
    if not scope or any(
        not re.fullmatch(r"openai/[a-z0-9.-]+\*?", code) for code in scope
    ):
        raise ValueError("Invalid OpenAI cache scope")
    return Writes(
        Decimal(normal[1]), Decimal(hour[1]), scope, amazon[1], Decimal(amazon[2])
    )


@dataclass(frozen=True)
class Tiers:
    priority: Decimal
    standard: str
    restricted: frozenset[str]
    openai_flex: Decimal
    google_flex: Decimal

    def multipliers(self, key: str) -> list[Multiplier]:
        if key.startswith("google/gemini-"):
            return [Multiplier.text(when=tier("flex"), factor=self.google_flex)]
        if not key.startswith("openai/"):
            return []
        priority = Decimal(1) if key == self.standard else self.priority
        rules = [
            Multiplier.text(
                when={"service_tier": {"in": ["fast", "priority"]}}, factor=priority
            )
        ]
        if key not in self.restricted:
            rules.append(Multiplier.text(when=tier("flex"), factor=self.openai_flex))
        return rules


def service_tiers(terms: str) -> Tiers:
    ((_, header, rows),) = tables(terms)
    if header != [
        "OpenAI model",
        "Response `service_tier` for `fast` or `priority`",
        "Token rates",
    ]:
        raise ValueError("Unknown Orchestrator service columns")
    (new, alias, fast), (label, default, base), (other, priority, cost) = rows
    fallback = re.fullmatch(r"[^:]+: `(openai/[a-z0-9.-]+)`", label)
    multiplier = re.fullmatch(rf"({NUMBER})× the listed rates", cost)
    if not (
        fallback
        and multiplier
        and cost == fast
        and new.startswith("GPT-6 models:")
        and other == "All other OpenAI models"
        and base == "Listed rates"
        and (alias, default, priority) == ("`fast`", "`default`", "`priority`")
        and '`service_tier: "fast"` as an alias for `priority`' in terms
    ):
        raise ValueError("Unrecognized Priority billing")
    flex = re.search(
        rf"`flex` costs ({NUMBER})× the listed token rates on supported OpenAI models",
        terms,
    )
    google = re.search(
        rf"Google Gemini models accept `flex`, which costs ({NUMBER})× the listed token rates",
        terms,
    )
    exceptions = terms.partition("Four OpenAI models reject `flex` with HTTP 400:")[
        2
    ].partition("Google Gemini")[0]
    blocked = frozenset(re.findall(r"`(openai/[a-z0-9.-]+)`", exceptions))
    if not flex or not google or len(blocked) != 4:
        raise ValueError("Unknown Orchestrator Flex availability")
    return Tiers(
        Decimal(multiplier[1]),
        fallback[1],
        blocked,
        Decimal(flex[1]),
        Decimal(google[1]),
    )


def count(value: str) -> int:
    if not re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})*", value):
        raise ValueError("Invalid Orchestrator limit")
    return int(value.replace(",", ""))


def chat(title: str, row: list[str], writes: Writes, tiers: Tiers) -> Offering:
    code, access, context, maximum, miss, output, hit = row
    key = identity(code)
    if not key.startswith(NAMESPACES[title] + "/") or not re.fullmatch(
        r"Tier \d+", access
    ):
        raise ValueError("Unknown Orchestrator offering")
    incoming = band(miss)
    write, hour = writes.charges(key, incoming)
    rates = token_rates(
        incoming, band(output), band(hit), write, reasoning=True, hour=hour
    )
    return listing(
        PROVIDER,
        NAME,
        URL,
        key,
        rates,
        context=count(context),
        output_limit=count(maximum),
        multipliers=tiers.multipliers(key),
    )


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    _, available = text.split("## Available Models")
    cards, media = available.split("## Image Models")
    _, billing = text.split("## Billing")
    costs, terms = billing.split("### Service Tiers")
    if "at the output rate otherwise" not in costs:
        raise ValueError("Unknown reasoning prices")
    writes = write_terms(costs)
    tiers = service_tiers(terms.split("\n## ", 1)[0])
    cards = re.sub(r"^> ?", "", cards, flags=re.MULTILINE).replace("[tab] ", "### ")
    result: list[Offering] = []
    seen = set()
    for title, header, rows in tables(cards):
        if title not in NAMESPACES or title in seen or header != HEADER:
            raise ValueError("Unknown Orchestrator pricing table")
        seen.add(title)
        result.extend(chat(title, row, writes, tiers) for row in rows)
    if not {"Anthropic", "OpenAI", "Google", "DeepSeek", "Amazon"} <= seen or len(
        result
    ) != len({m.upstream_id for m in result}):
        raise ValueError("Incomplete or conflicting Orchestrator rates")
    expire_promotions(cards, result)
    image_text, video_text = media.split("## Video Models")
    result.extend(
        listing(
            PROVIDER,
            NAME,
            URL,
            key,
            rates,
            kind="image",
            inputs=["text"],
            outputs=["image"],
        )
        for key, rates in images(image_text).items()
    )
    result.extend(
        listing(
            PROVIDER,
            NAME,
            URL,
            key,
            [rate],
            kind="video",
            inputs=["text", "image"],
            outputs=["video"],
            summary="Choose a resolution and enter 4, 6, 8, 12 or 30 video seconds per generation.",
        )
        for key, rate in videos(
            video_text.split("## Access by Usage Tier", 1)[0]
        ).items()
    )
    return result


def notices(body: bytes, _models: list[Offering]) -> dict[str, Notice | None]:
    text, media = body.decode().split("## Image Models")
    found = sunsets(text)
    for until, old, new in re.findall(
        rf"deprecated\. It sunsets on ({DATE})\. [^\n]*?If you call `({MODEL})`, change to `({MODEL})`",
        text,
    ):
        found[old] = Notice(retirement=day(until), replacements=[new])
    for key, until, first, second in re.findall(
        rf"`({MODEL})` is deprecated\. It sunsets on ({DATE}),[^\n]*?change to `({MODEL})` or `({MODEL})`",
        media,
    ):
        found[key] = Notice(retirement=day(until), replacements=[first, second])
    return found


feed = ProviderFeed(
    PROVIDER,
    "Perplexity Orchestrator pricing",
    URL,
    parse,
    pricing_only=True,
    notices=notices,
)
