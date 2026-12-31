"""Resolve an exact offering without fetching data or submitting inference."""

from datetime import UTC, datetime
from decimal import Decimal

from ..schemas.catalog import Offering, Source
from ..schemas.estimates import Charge, Estimate, Workload
from ..schemas.pricing import Condition, Rate
from .conditions import attributes, dimensions, matched_dimensions
from .tariffs import resolve

# Workload quantities are separate. Cache hits and reasoning tokens are never
# charged a second time as ordinary input/output.
COMPONENTS = {
    "input_tokens": ("text", "input", "token"),
    "output_tokens": ("text", "output", "token"),
    "reasoning_tokens": ("text", "output", "token"),
    "cache_read_tokens": ("text", "input", "token"),
    "cache_write_tokens": ("text", "input", "token"),
    "storage_token_hours": ("text", "input", "token"),
    "audio_input_tokens": ("audio", "input", "token"),
    "audio_output_tokens": ("audio", "output", "token"),
    "audio_cached_tokens": ("audio", "input", "token"),
    "image_cached_tokens": ("image", "input", "token"),
    "image_input_tokens": ("image", "input", "token"),
    "image_output_tokens": ("image", "output", "token"),
    "input_characters": ("text", "input", "character"),
    "output_characters": ("text", "output", "character"),
    "input_images": ("image", "input", "image"),
    "images": ("image", "output", "image"),
    "megapixels": ("image", "output", "megapixel"),
    "audio_input_seconds": ("audio", "input", "second"),
    "audio_output_seconds": ("audio", "output", "second"),
    "input_megapixels": ("image", "input", "megapixel"),
    "video_input_tokens": ("video", "input", "token"),
    "video_output_tokens": ("video", "output", "token"),
    "grounded_prompts": ("web_search", "request", "grounded_prompt"),
    "maps_grounded_prompts": ("maps_search", "request", "grounded_prompt"),
    "video_input_seconds": ("video", "input", "second"),
    "video_seconds": ("video", "output", "second"),
    "video_tokens": ("video", "request", "token"),
    "video_session_seconds": ("video_session", "request", "second"),
    "standby_seconds": ("standby", "request", "second"),
    "session_seconds": ("session", "request", "second"),
    "client_messages": ("session", "request", "message"),
    "maps_searches": ("maps_search", "request", "search"),
    "searches": ("web_search", "request", "search"),
    "search_units": ("rerank", "request", "search_unit"),
    "tool_calls": ("tool", "request", "request"),
    "requests": ("request", "request", "request"),
}


def component_price(component: str, rate: Rate, work: Workload) -> Decimal | None:
    cache = rate.cache
    if cache and work.explicit_cache:
        selected = cache.explicit
    else:
        selected = cache
    if component in {"cache_read_tokens", "audio_cached_tokens", "image_cached_tokens"}:
        return selected.read if selected else None
    if component == "cache_write_tokens":
        write = selected.write if selected else None
        if isinstance(write, dict):
            return write.get(work.cache_ttl or "")
        return write if not work.cache_ttl else None
    if component == "storage_token_hours":
        if selected and selected.storage is not None:
            return selected.storage
        return cache.storage if cache else None
    if component == "reasoning_tokens":
        return rate.reasoning
    return rate.price


def estimate(model: Offering, work: Workload, sources: list[Source]) -> Estimate:
    instant = (work.at or datetime.now(UTC)).astimezone(UTC)
    attrs = attributes(work, instant)
    lines: list[Charge] = []
    applied: list[Condition] = []
    warnings: list[str] = []
    regional = [r for r in model.routes if r.region == work.region]
    if work.route or regional:
        if work.route:
            route = next((r for r in model.routes if r.id == work.route), None)
        else:
            route = regional[0] if len(regional) == 1 else None
        if route:
            if route.region:
                if work.region not in {"global", route.region}:
                    warnings.append("Route and region disagree.")
                attrs["region"] = "global"
            model = model.model_copy(
                update={
                    "tariff": route.tariff,
                    "prices": None,
                    "price_source": route.source,
                    "context": (
                        route.context or model.context
                        if route.region
                        else route.context
                    ),
                    "output_limit": (
                        route.output_limit or model.output_limit
                        if route.region
                        else route.output_limit
                    ),
                }
            )
            applied.append({"route": {"equals": route.id}})
        else:
            warnings.append("Unknown route.")
    if (
        work.explicit_cache
        and model.cache_block_tokens
        and work.cache_write_tokens % model.cache_block_tokens
    ):
        warnings.append(
            f"Explicit cache writes require blocks of {model.cache_block_tokens} tokens."
        )
    tariff = model.tariff
    rules = tariff.multipliers if tariff else []
    rates = tariff.rates if tariff else []
    if model.access != "api" or model.status in {"retired", "missing"}:
        warnings.append("No billable API offering.")
    if tariff:
        if (tariff.effective_from and instant.date() < tariff.effective_from) or (
            tariff.effective_until and instant.date() >= tariff.effective_until
        ):
            warnings.append("Requested time is outside the published price window.")
        warnings.extend(tariff.notes)
    if (
        model.price_review
        and not model.price_review.reviewed
        <= instant.date()
        < model.price_review.expires
    ):
        warnings.append("Price correction does not cover the requested time.")
    if work.prompt_size < work.counted_tokens:
        warnings.append("Context cannot exclude submitted prompt tokens.")
    output = (
        work.output_tokens
        + work.reasoning_tokens
        + work.audio_output_tokens
        + work.video_output_tokens
        + work.image_output_tokens
    )
    if (
        (model.input_limit and work.prompt_size > model.input_limit)
        or (model.context and work.prompt_size + output > model.context)
        or (model.output_limit and output > model.output_limit)
    ):
        warnings.append("Workload exceeds the published token limits.")
    by_key: dict[tuple[str, str, str], Rate] = {
        (r.modality, r.direction, r.unit): r for r in rates
    }
    if any(r.modality == "session" for r in rates) and not (
        work.session_seconds or work.video_session_seconds or work.standby_seconds
    ):
        warnings.append("Provide the billable session duration.")
    selectors = {key for r in rates for o in r.overrides for key in dimensions(o.when)}
    selectors.update(key for rule in rules for key in dimensions(rule.when))
    used: set[str] = set()
    for component, (modality, direction, unit) in COMPONENTS.items():
        units = Decimal(str(getattr(work, component)))
        if not units:
            continue
        rate = by_key.get((modality, direction, unit))
        if not rate and unit == "second":
            rate = by_key.get((modality, direction, "minute")) or by_key.get(
                (modality, direction, "hour")
            )
        if not rate:
            if component != "requests" and not (
                component in {"megapixels", "input_images"} and component in selectors
            ):
                warnings.append(f"No rate for {component}.")
            continue
        missing: set[str] = set()
        triggered: list[Condition] = []
        selected = resolve(
            rate,
            rate.multipliers if rate.source else [*rules, *rate.multipliers],
            attrs,
            triggered,
            missing,
        )
        if rate.require_match and not any(o.when in triggered for o in rate.overrides):
            warnings.append(f"No matching rate variant for {component}.")
            continue
        # Independent factors may stack, but two absolute replacements do
        # not establish the price at the intersection of those selectors.
        axes = [
            matched_dimensions(change.when, attrs)
            & {"context", "service_tier", "region", "batch"}
            for change in rate.overrides
            if change.when in triggered and change.price is not None
        ]
        if axes and set.union(*axes) not in axes:
            warnings.append(f"No combined price for {component} at these settings.")
            continue
        for condition in triggered:
            used.update(matched_dimensions(condition, attrs))
            if condition not in applied:
                applied.append(condition)
        if missing:
            warnings.append(
                f"Cannot resolve {component} without {', '.join(sorted(missing))}."
            )
            continue
        price = component_price(component, selected, work)
        if price is None:
            warnings.append(f"No matching charge for {component}.")
            continue
        units = max(units, rate.minimum or Decimal(0))
        if component != "requests":
            units *= work.requests
        allowance = rate.included_daily or rate.included_monthly
        if allowance:
            prior = getattr(work, component + "_used", None)
            if prior is None:
                period = "daily" if rate.included_daily else "monthly"
                warnings.append(
                    f"Provide prior {period} usage for {component.replace('_', ' ')}."
                )
                continue
            units = max(Decimal(0), units - max(0, allowance - prior))
        quantity = rate.quantity * {"minute": 60, "hour": 3600}.get(rate.unit, 1)
        source = rate.source or model.price_source or model.source
        lines.append(
            Charge(
                component=component,
                unit="token-hour" if component == "storage_token_hours" else unit,
                units=units,
                quantity=quantity,
                price=price,
                cost=units * price / quantity,
                source=source,
            )
        )
    for key, default in [
        ("batch", False),
        ("region", "global"),
        ("service_tier", "standard"),
        ("completion_window", "soonest"),
    ]:
        if attrs[key] != default and key not in used:
            warnings.append(f"No applicable {key} price.")
    if (
        work.batch
        and work.service_tier != "standard"
        and not any(
            {"batch", "service_tier"} <= matched_dimensions(c, attrs) for c in applied
        )
    ):
        warnings.append("No combined batch and service tier rate.")
    for option in ("multilingual", "diarize", "keyterm", "redact", "detect_entities"):
        if attrs[option] and option not in used:
            warnings.append(f"No applicable {option} rate for this transcription mode.")
    if not lines and not warnings:
        warnings.append("No priced quantities supplied.")
    if any(
        s.stale
        and (s.url == model.source or any(line.source == s.url for line in lines))
        for s in sources
    ):
        warnings.append("Pricing or listing source is stale.")
    # Combine like denominators before division so fractions of a minute
    # or hour cannot contribute rounding noise to an otherwise exact total.
    subtotals: dict[int, Decimal] = {}
    for line in lines:
        subtotals[line.quantity] = (
            subtotals.get(line.quantity, Decimal(0)) + line.units * line.price
        )
    subtotal = sum(
        (value / quantity for quantity, value in subtotals.items()), Decimal(0)
    )
    return Estimate(
        provider=model.provider,
        upstream_id=model.upstream_id,
        at=instant,
        sources=sources,
        applied=applied,
        lines=lines,
        subtotal=subtotal,
        total=None if warnings else subtotal,
        warnings=warnings,
    )
