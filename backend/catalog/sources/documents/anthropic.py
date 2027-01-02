"""Claude API pricing, including cache durations and stackable token discounts."""

import re
from decimal import Decimal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, Multiplier, Rate
from ..claude import ALIASES
from ..feeds import ProviderFeed
from ..listings import listing
from .tables import pair, tables, usd, variant

URL = "https://platform.claude.com/docs/en/about-claude/pricing.md"
# Exact rate-card rows reviewed against the Claude API ID and model status tables:
# https://platform.claude.com/docs/en/about-claude/models/overview
# https://platform.claude.com/docs/en/about-claude/model-deprecations
# Never synthesize an ID, or transfer these rates to a partner hosting Claude.
API_IDS = {
    "Claude Fable 5.2": "claude-fable-5-2",
    "Claude Fable 5.1": "claude-fable-5-1",
    "Claude Fable 5": "claude-fable-5",
    "Claude Mythos 5.2": "claude-mythos-5-2",
    "Claude Mythos 5.1": "claude-mythos-5-1",
    "Claude Mythos 5": "claude-mythos-5",
    "Claude Opus 5.6": "claude-opus-5-6",
    "Claude Opus 5.5": "claude-opus-5-5",
    "Claude Opus 5": "claude-opus-5",
    "Claude Opus 4.8": "claude-opus-4-8",
    "Claude Opus 4.7": "claude-opus-4-7",
    "Claude Opus 4.6": "claude-opus-4-6",
    "Claude Opus 4.5": "claude-opus-4-5-20251101",
    "Claude Sonnet 5.6": "claude-sonnet-5-6",
    "Claude Sonnet 5.5": "claude-sonnet-5-5",
    "Claude Sonnet 5": "claude-sonnet-5",
    "Claude Sonnet 4.6": "claude-sonnet-4-6",
    "Claude Haiku 5.5": "claude-haiku-5-5",
    "Claude Haiku 4.5": "claude-haiku-4-5-20251001",
}
# The fast-mode table includes cloud-only rates, e.g. Opus 5.6.
# https://platform.claude.com/docs/en/build-with-claude/fast-mode#feature-availability
FAST_ON_CLAUDE_API = {
    "Claude Fable 5.2",
    "Claude Mythos 5.2",
    "Claude Opus 5.5",
    "Claude Opus 5",
}
COLUMNS = [
    "Model",
    "Base input tokens",
    "5m cache writes",
    "1h cache writes",
    "Cache hits and refreshes",
    "Output tokens",
]


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    active: dict[str, list[Rate]] = {}
    thresholds: dict[str, int] = {}
    rules: dict[str, list[Multiplier]] = {}
    for heading, header, rows in tables(text):
        if heading == "Fast mode pricing" and header == ["Model", "Input", "Output"]:
            for label, first, last in rows:
                if label in active and label in FAST_ON_CLAUDE_API:
                    factor = usd(first) / active[label][0].price
                    if usd(last) != active[label][1].price * factor:
                        raise ValueError("Asymmetric fast rates")
                    rules[label].append(
                        Multiplier.text(
                            when={"service_tier": {"equals": "fast"}},
                            factor=factor,
                        )
                    )
        if header != COLUMNS:
            continue
        for name, first, short, long, hit, last in rows:
            label = name.split(" (", 1)[0]
            if label not in API_IDS or "retired" in name:
                continue
            span = re.search(r"\(for prompts (up to|over) ([\d,]+) tokens\)", name)
            incoming, outgoing = usd(first), usd(last)
            cache = CacheCost(read=usd(hit), write={"5m": usd(short), "1h": usd(long)})
            if span:
                threshold = int(span[2].replace(",", ""))
                if span[1] == "over":
                    if thresholds.pop(label, None) != threshold:
                        raise ValueError("Non-contiguous Claude tiers")
                    variant(
                        active[label],
                        {"context": {"gt": threshold}},
                        incoming,
                        outgoing,
                        cache,
                        reasoning=True,
                    )
                    continue
                thresholds[label] = threshold
            if label in active:
                raise ValueError("Duplicate Claude base rates")
            active[label] = pair(incoming, outgoing, cache, reasoning=True)
            rules[label] = []
    if thresholds:
        raise ValueError("Missing Claude long-context rates")
    batch = re.search(
        r"Batch API allows .*? with a (\d+) percent discount on both input and output tokens",
        text,
    )
    residency = re.search(
        r"For Claude 4\.6 and later models, specifying US-only inference .*?incurs a (\d+(?:\.\d+)?)x multiplier",
        text,
    )
    search = re.search(
        r"On the Claude API, web search costs \*\*(\$[.\d]+) USD per ([\d,]+) searches",
        text,
    )
    result = []
    for label, rates in active.items():
        if batch:
            rules[label].append(
                Multiplier.text(
                    when={"batch": {"equals": True}},
                    factor=1 - Decimal(batch[1]) / 100,
                )
            )
        if residency and not label.endswith(" 4.5"):
            rules[label].append(
                Multiplier.text(
                    when={"region": {"equals": "us"}},
                    factor=Decimal(residency[1]),
                )
            )
        if search:
            rates.append(
                Rate(
                    modality="web_search",
                    direction="request",
                    unit="search",
                    quantity=int(search[2].replace(",", "")),
                    price=usd(search[1]),
                )
            )
        model = listing(
            "anthropic",
            "Anthropic",
            URL,
            API_IDS[label],
            rates,
            name=label,
            multipliers=rules[label],
        )
        result.append(model)
        if alias := ALIASES.get(model.upstream_id):
            result.append(model.model_copy(deep=True, update={"upstream_id": alias}))
    return result


feed = ProviderFeed(
    "anthropic", "Anthropic pricing", URL, parse, pricing_only=True, revision=2
)
