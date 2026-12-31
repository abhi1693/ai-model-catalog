"""Paid Gemini Developer API tables. Read the service tier and explicit API ID."""

import re
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from ...schemas.catalog import Offering
from ...schemas.pricing import CacheCost, CacheRates, Condition, Rate, RateOverride
from ..feeds import ProviderFeed
from ..listings import MILLION, decimal, listing
from .tables import pair, tier, usd, variant

URL = "https://aistudio.google.com/docs/pricing.md"
MONEY = r"(\$\d+(?:\.\d+)?)"
DATE = r"([A-Za-z]+ \d{1,2}, \d{4})"
STORAGE = " / 1,000,000 tokens per hour (storage price)"
# Together with the explicit token floor and family listings in /docs/caching.
GEMINI_4 = {"gemini-4-carbon", "gemini-4-neon", "gemini-4-hydrogen", "gemini-helium"}
# Google links API IDs above the table, but identifies each paid row by feature.
LYRIA_FEATURES = {
    "lyria-3-clip-preview": "Lyria 3 Clip Preview (30s)",
    "lyria-3-pro-preview": "Lyria 3 Pro Preview (Full Song)",
    "lyria-3.5": "Lyria 3.5 (Full Song)",
    "lyria-4": "Lyria 4 (Full Song)",
}


def day(text: str) -> str:
    return datetime.strptime(text, "%B %d, %Y").date().isoformat()


def paid_rows(
    html: str, column: str = "Paid Tier, per 1M tokens in USD"
) -> list[tuple[str, str]]:
    rows = [
        [
            " ".join(c.split())
            for c in re.findall(r"<t[dh]>(.*?)</t[dh]>", row, re.DOTALL)
        ]
        for row in re.findall(r"<tr>(.*?)</tr>", html, re.DOTALL)
    ]
    if not rows or not rows[0] or rows[0][-1] != column:
        return []
    return [
        (
            r[0],
            r[-1]
            .replace("\\", "")
            .replace("  ", " ")
            .replace("*Same as Standard* ", ""),
        )
        for r in rows[1:]
        if len(r) == len(rows[0])
    ]


def values(cell: str) -> tuple[Decimal, Condition, Decimal]:
    if match := re.fullmatch(
        MONEY + r" through " + DATE + r"\. " + MONEY + " starting " + DATE + r"\.", cell
    ):
        if datetime.strptime(match[2], "%B %d, %Y") + timedelta(
            days=1
        ) != datetime.strptime(match[4], "%B %d, %Y"):
            raise ValueError("Non-contiguous Gemini dates")
        return usd(match[1]), {"date": {"gte": day(match[4])}}, usd(match[3])
    if match := re.fullmatch(
        MONEY
        + r", prompts <= (?P<size>\d+)k tokens "
        + MONEY
        + r", prompts > (?P=size)k(?: tokens)?",
        cell,
    ):
        return usd(match[1]), {"context": {"gt": int(match[2]) * 1000}}, usd(match[3])
    return usd(cell), {}, usd(cell)


def cache_cost(price: Decimal, read: Decimal, storage: Decimal | None) -> CacheCost:
    # Implicit cache creation before a published surcharge costs the normal input rate.
    return CacheCost(
        read=read,
        write=price,
        storage=storage,
        explicit=CacheRates(read=read, write=price) if storage is not None else None,
    )


def text_and_audio(cell: str) -> tuple[str, Decimal | None]:
    if match := re.fullmatch(
        MONEY + r" \(text / image / video\) " + MONEY + r" \(audio\)", cell
    ):
        return match[1], usd(match[2])
    if match := re.fullmatch(MONEY + r" \(text / image / video / audio\)", cell):
        return match[1], usd(match[1])
    return cell.replace(" (text / image / video / audio)", ""), None


def add_tier(
    rates: list[Rate],
    name: str,
    table: dict[str, str],
    surcharge: tuple[str, Decimal] | None,
) -> None:
    when = tier(name)
    inputs = table.get("Input price") or table["Input price (text, image, video)"]
    incoming, audio = text_and_audio(inputs)
    cache_cell = table["Context caching price"].split(" Implicit caching only")[0]
    storage = storage_new = None
    storage_rule: Condition = {}
    if STORAGE in cache_cell:
        at = cache_cell.rindex("$", 0, cache_cell.index(STORAGE))
        storage, storage_rule, storage_new = values(
            cache_cell[at:].replace(STORAGE, "")
        )
        cache_cell = cache_cell[:at].strip()
    read, audio_read = text_and_audio(cache_cell)
    first, rule, next_first = values(incoming)
    last, output_rule, next_last = values(
        table["Output price (including thinking tokens)"]
    )
    hit, cache_rule, next_hit = values(read)
    if (
        rule != output_rule
        or rule != cache_rule
        or storage_rule
        and rule != storage_rule
    ):
        raise ValueError("Incompatible Gemini pricing intervals")
    cost = cache_cost(first, hit, storage)
    if when:
        variant(rates, when, first, last, cost, reasoning=True)
    else:
        rates.extend(pair(first, last, cost, reasoning=True))
    if rule:
        variant(
            rates,
            {**when, **rule},
            next_first,
            next_last,
            cache_cost(next_first, next_hit, storage_new),
            reasoning=True,
        )
    if surcharge:
        start, factor = surcharge
        rates[0].overrides.append(
            RateOverride(
                when={**when, "date": {"gte": start}},
                cache=CacheCost(write=first * factor),
            )
        )
    if audio is not None:
        cache = CacheCost(read=audio_read)
        if not when:
            rates.append(
                Rate(
                    modality="audio",
                    direction="input",
                    price=audio,
                    cache=cache,
                    quantity=MILLION,
                )
            )
        else:
            rate = next((r for r in rates if r.modality == "audio"), None)
            if rate:
                rate.overrides.append(
                    RateOverride(
                        when=when, price=audio, cache=cache, replace_cache=True
                    )
                )


def search_fees(table: dict[str, str]) -> list[Rate]:
    result = []
    for key, cell in table.items():
        if key.startswith("Grounding with Google Search"):
            mode: Literal["web_search", "maps_search"] = "web_search"
            pattern = (
                r"([0-9,]+) free search queries per month .*?then "
                + MONEY
                + r" per ([0-9,]+) search queries"
            )
        elif key.startswith("Grounding with Google Maps"):
            mode = "maps_search"
            pattern = (
                r"([0-9,]+) requests per month \(free, shared .*?then "
                + MONEY
                + r" / ([0-9,]+) search queries"
            )
        else:
            continue
        daily = re.search(
            r"([0-9,]+) RPD \(free[^)]*\), then "
            + MONEY
            + r" / ([0-9,]+) grounded prompts",
            cell,
        )
        match = daily or re.search(pattern, cell)
        if match:
            allowance = int(match[1].replace(",", ""))
            result.append(
                Rate(
                    modality=mode,
                    direction="request",
                    unit="grounded_prompt" if daily else "search",
                    quantity=int(match[3].replace(",", "")),
                    price=usd(match[2]),
                    included_daily=allowance if daily else None,
                    included_monthly=None if daily else allowance,
                )
            )
    return result


def songs(section: str) -> list[Offering]:
    heading, _, body = section.partition("<table>")
    refs = re.findall(r"\[`(lyria-[a-z0-9.-]+)`\]\(/docs/models/\1\)", heading)
    if not refs or "</table>" not in body:
        return []
    rows = paid_rows(body.partition("</table>")[0], "Paid Tier, per request in USD")
    result = []
    for key in dict.fromkeys(refs):
        feature = LYRIA_FEATURES.get(key)
        cells = [cell for label, cell in rows if label == feature]
        if len(cells) != 1:
            continue
        fee = re.fullmatch(MONEY + r" per song\*?", cells[0])
        if not fee:
            continue
        rate = Rate(
            modality="request",
            direction="request",
            unit="song",
            quantity=1,
            price=usd(fee[1]),
        )
        result.append(
            listing(
                "gemini", "Google", URL, key, [rate], kind="audio", outputs=["audio"]
            )
        )
    return result


def parse(body: bytes) -> list[Offering]:
    text = body.decode()
    change = re.search(
        r"Starting "
        + DATE
        + r", cache writes on all Gemini 4 models cost ([0-9.]+)x your service tier",
        text,
    )
    result = []
    for section in re.split("^## ", text, flags=re.MULTILINE)[1:]:
        ref = re.search(
            r"^\*\[`(gemini-[a-z0-9.-]+)`]\(/docs/models/\1\)", section, re.MULTILINE
        )
        if not ref:
            result.extend(songs(section))
            continue
        key = ref[1]
        surcharge = (
            (day(change[1]), decimal(change[2])) if change and key in GEMINI_4 else None
        )
        rates: list[Rate] = []
        inputs_for_model: list[str] = []
        for name, html in re.findall(
            r"^(Standard|Batch|Flex|Priority)\s+<table>(.*?)</table>",
            section,
            re.MULTILINE | re.DOTALL,
        ):
            table = dict(paid_rows(html))
            # Only take structured text tariffs. Specialty models have other billing units.
            if (
                "Output price (including thinking tokens)" not in table
                or "Context caching price" not in table
            ):
                continue
            if name != "Standard" and not rates:
                continue
            inputs_for_model.append(
                table.get("Input price") or table["Input price (text, image, video)"]
            )
            add_tier(rates, name.lower(), table, surcharge)
            if name == "Standard":
                rates.extend(search_fees(table))
        if rates:
            if all("text / image / video" in cell for cell in inputs_for_model):
                for modality in ("image", "video"):
                    rates.append(rates[0].model_copy(update={"modality": modality}))
            result.append(
                listing(
                    "gemini",
                    "Google",
                    URL,
                    key,
                    rates,
                    name=section.splitlines()[0].split(" {#")[0],
                )
            )
    return result


feed = ProviderFeed(
    "gemini", "Gemini pricing", URL, parse, pricing_only=True, revision=3
)
