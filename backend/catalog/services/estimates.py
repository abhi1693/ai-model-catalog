"""Resolve an exact offering without fetching data or submitting inference."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import NamedTuple

from ..schemas.catalog import Offering, Source
from ..schemas.estimates import Charge, Estimate, Workload
from ..schemas.pricing import Condition, Direction, Modality, Rate, Unit
from .conditions import attributes, dimensions, matched_dimensions
from .schedule import price_window
from .tariffs import resolve


class Component(NamedTuple):
    modality: Modality
    direction: Direction
    unit: Unit
    quantity: int | float
    prior: int | None = None


def tile_usage(work: Workload, per_step: bool) -> dict[str, Component]:
    if per_step:
        return {
            "output_tile_steps": Component(
                "image",
                "output",
                "tile_512_step",
                work.output_tiles * work.diffusion_steps,
            ),
            "input_tile_steps": Component(
                "image",
                "input",
                "tile_512_step",
                work.input_tiles * work.diffusion_steps,
            ),
        }
    return {
        "output_tiles": Component("image", "output", "tile_512", work.output_tiles),
        "input_tiles": Component("image", "input", "tile_512", work.input_tiles),
        "diffusion_steps": Component("image", "output", "step", work.diffusion_steps),
    }


def components(work: Workload, *, per_song: bool) -> dict[str, Component]:
    """Keep cached, reasoning and regular tokens disjoint and quotas per meter."""
    return {
        "input_tokens": Component("text", "input", "token", work.input_tokens),
        "output_tokens": Component("text", "output", "token", work.output_tokens),
        "reasoning_tokens": Component("text", "output", "token", work.reasoning_tokens),
        "cache_read_tokens": Component(
            "text", "input", "token", work.cache_read_tokens
        ),
        "cache_write_tokens": Component(
            "text", "input", "token", work.cache_write_tokens
        ),
        "storage_token_hours": Component(
            "text", "input", "token", work.storage_token_hours
        ),
        "audio_input_tokens": Component(
            "audio", "input", "token", work.audio_input_tokens
        ),
        "audio_output_tokens": Component(
            "audio", "output", "token", work.audio_output_tokens
        ),
        "audio_cached_tokens": Component(
            "audio", "input", "token", work.audio_cached_tokens
        ),
        "image_cached_tokens": Component(
            "image", "input", "token", work.image_cached_tokens
        ),
        "image_input_tokens": Component(
            "image", "input", "token", work.image_input_tokens
        ),
        "image_output_tokens": Component(
            "image", "output", "token", work.image_output_tokens
        ),
        "input_characters": Component(
            "text", "input", "character", work.input_characters
        ),
        "output_characters": Component(
            "text", "output", "character", work.output_characters
        ),
        "pages": Component("document", "input", "page", work.pages),
        "input_images": Component("image", "input", "image", work.input_images),
        "images": Component("image", "output", "image", work.images),
        "megapixels": Component("image", "output", "megapixel", work.megapixels),
        "audio_input_seconds": Component(
            "audio", "input", "second", work.audio_input_seconds
        ),
        "audio_output_seconds": Component(
            "audio", "output", "second", work.audio_output_seconds
        ),
        "input_megapixels": Component(
            "image", "input", "megapixel", work.input_megapixels
        ),
        "video_input_tokens": Component(
            "video", "input", "token", work.video_input_tokens
        ),
        "video_output_tokens": Component(
            "video", "output", "token", work.video_output_tokens
        ),
        "grounded_prompts": Component(
            "web_search",
            "request",
            "grounded_prompt",
            work.grounded_prompts,
            work.grounded_prompts_used,
        ),
        "maps_grounded_prompts": Component(
            "maps_search",
            "request",
            "grounded_prompt",
            work.maps_grounded_prompts,
            work.maps_grounded_prompts_used,
        ),
        "video_input_seconds": Component(
            "video", "input", "second", work.video_input_seconds
        ),
        "video_megapixel_seconds": Component(
            "video", "output", "megapixel_second", work.video_megapixel_seconds
        ),
        "video_seconds": Component("video", "output", "second", work.video_seconds),
        "video_tokens": Component("video", "request", "token", work.video_tokens),
        "video_session_seconds": Component(
            "video_session", "request", "second", work.video_session_seconds
        ),
        "standby_seconds": Component(
            "standby", "request", "second", work.standby_seconds
        ),
        "session_seconds": Component(
            "session", "request", "second", work.session_seconds
        ),
        "client_messages": Component(
            "session", "request", "message", work.client_messages
        ),
        "maps_searches": Component(
            "maps_search",
            "request",
            "search",
            work.maps_searches,
            work.maps_searches_used,
        ),
        "searches": Component(
            "web_search", "request", "search", work.searches, work.searches_used
        ),
        "search_units": Component(
            "rerank", "request", "search_unit", work.search_units
        ),
        "tool_calls": Component("tool", "request", "request", work.tool_calls),
        "requests": Component(
            "request", "request", "song" if per_song else "request", work.requests
        ),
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


def billable_parts(
    component: str, units: Decimal, price: Decimal, rate: Rate, requests: int
) -> list[tuple[str, Decimal, Decimal]]:
    """Split the per-request minimum from the proportional remainder."""
    if rate.additional_unit_price is None:
        return [(component, units, price)]
    first = Decimal(requests)
    parts = [("first_megapixel", first, price)]
    if units > first:
        parts.append(
            ("additional_megapixels", units - first, rate.additional_unit_price)
        )
    return parts


def unavailable(
    model: Offering, instant: datetime, sources: list[Source], reason: str
) -> Estimate:
    return Estimate(
        provider=model.provider,
        upstream_id=model.upstream_id,
        at=instant,
        sources=sources,
        applied=[],
        lines=[],
        subtotal=Decimal(0),
        total=None,
        warnings=[reason],
    )


def estimate(model: Offering, work: Workload, sources: list[Source]) -> Estimate:
    instant = (work.at or datetime.now(UTC)).astimezone(UTC)
    retirement = model.retirement
    if (retirement and instant.date() >= retirement) or (
        retirement is None and model.status == "retired"
    ):
        reason = (
            f"No estimate is available from the retirement date, {retirement} at 00:00 UTC."
            if retirement
            else "This offering is retired."
        )
        return unavailable(model, instant, sources, reason)
    attrs = attributes(work, instant)
    lines: list[Charge] = []
    applied: list[Condition] = []
    warnings: list[str] = []
    if work.route:
        matches = [r for r in model.routes if r.id == work.route]
        if not matches:
            return unavailable(model, instant, sources, "Unknown route.")
    else:
        matches = [r for r in model.routes if r.region == work.region]
    if len(matches) > 1:
        options = ", ".join(r.id for r in matches)
        return unavailable(
            model, instant, sources, f"Multiple routes match. Choose one of {options}."
        )
    if matches:
        route = matches[0]
        if route.region:
            if work.region not in {"global", route.region}:
                return unavailable(
                    model, instant, sources, "Route and region disagree."
                )
            attrs["region"] = "global"
        route_details: dict[str, object] = {
            "tariff": route.tariff,
            "prices": None,
            "price_source": route.source,
            "context": (
                route.context or model.context if route.region else route.context
            ),
            "output_limit": (
                route.output_limit or model.output_limit
                if route.region
                else route.output_limit
            ),
        }
        model = model.model_copy(update=route_details)
        applied.append({"route": {"equals": route.id}})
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
    if model.pricing_status == "variable":
        if model.listed_prices:
            return unavailable(
                model,
                instant,
                sources,
                "The final charge depends on metered energy. Check the provider's usage record.",
            )
        if model.variable_reason == "provider_reported":
            return unavailable(
                model,
                instant,
                sources,
                "The provider reports the final charge. Listed token prices are estimates.",
            )
        warnings.append("Variable pricing depends on the model selected by the router.")
    if model.access != "api" or model.status == "missing":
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
    image = by_key.get(("image", "output", "megapixel"))
    if image and image.minimum and not work.megapixels:
        warnings.append("Provide the output megapixels per request.")
    # Token-metered video may also be retained in a later turn without new tokens.
    if ("video", "input", "token") in by_key:
        attrs["input_video"] = bool(work.video_input_tokens or work.input_video)
    if any(r.modality == "session" for r in rates) and not (
        work.session_seconds or work.video_session_seconds or work.standby_seconds
    ):
        warnings.append("Provide the billable session duration.")
    selectors = {key for r in rates for o in r.overrides for key in dimensions(o.when)}
    selectors.update(key for rule in rules for key in dimensions(rule.when))
    used: set[str] = set()
    usage = components(work, per_song=("request", "request", "song") in by_key)
    per_step = ("image", "output", "tile_512_step") in by_key
    if (per_step or ("image", "output", "tile_512") in by_key) and not (
        work.output_tiles and work.diffusion_steps
    ):
        warnings.append("Provide output tiles and diffusion steps per request.")
    if work.output_tiles or work.input_tiles or work.diffusion_steps:
        usage.update(tile_usage(work, per_step))
    for component, (modality, direction, unit, quantity_used, prior) in usage.items():
        if not quantity_used:
            continue
        units = Decimal(str(quantity_used))
        rate = by_key.get((modality, direction, unit))
        if not rate and component == "reasoning_tokens":
            # Image-only output can carry its own reasoning fee. Never
            # substitute the image token price for a missing reasoning rate.
            rate = by_key.get(("image", "output", "token"))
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
            if prior is None:
                period = "daily" if rate.included_daily else "monthly"
                warnings.append(
                    f"Provide prior {period} usage for {component.replace('_', ' ')}."
                )
                continue
            units = max(Decimal(0), units - max(0, allowance - prior))
        quantity = rate.quantity * {"minute": 60, "hour": 3600}.get(rate.unit, 1)
        source = rate.source or model.price_source or model.source
        lines.extend(
            Charge(
                component=part,
                unit="token-hour" if component == "storage_token_hours" else unit,
                units=count,
                quantity=quantity,
                price=amount,
                cost=count * amount / quantity,
                source=source,
            )
            for part, count, amount in billable_parts(
                component, units, price, rate, work.requests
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
    if any(line.source in model.retained_prices for line in lines) or any(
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
        valid_until=None if warnings else price_window(model, instant)[1],
        warnings=warnings,
    )
