"""Apply complete, time-limited corrections to exact public offerings."""

from datetime import date

from ..schemas.catalog import Offering
from ..schemas.pricing import Correction, PriceReview
from .evidence import compare
from .pricing_info import describe_prices
from .tariffs import token_prices


def corrected(
    models: list[Offering], rules: list[Correction], today: date
) -> list[Offering]:
    if not rules:
        return models
    active: dict[tuple[str, str], Correction] = {}
    for rule in rules:
        if rule.reviewed <= today < rule.expires:
            key = rule.provider, rule.upstream_id
            if key in active:
                raise ValueError("Overlapping price overrides")
            active[key] = rule
    result = []
    for model in models:
        match = active.get((model.provider, model.upstream_id))
        if (
            match is not None
            and model.access == "api"
            and (
                match.mode == "replace"
                or (
                    model.pricing_status != "variable"
                    and model.prices is None
                    and not model.has_rates
                )
            )
        ):
            prices = token_prices(match.tariff.rates)
            model = model.model_copy(
                update={
                    "prices": prices,
                    "listed_prices": None,
                    "current_rates": None,
                    "discount": None,
                    "cache_block_tokens": None,
                    "comparisons": (
                        [
                            compare(prices, other, other.source)
                            for other in model.comparisons
                        ]
                        if prices
                        else []
                    ),
                    "has_rates": True,
                    "tariff": match.tariff,
                    "price_source": str(match.source),
                    "price_review": PriceReview(
                        reviewed=match.reviewed,
                        expires=match.expires,
                        reason=match.reason,
                    ),
                }
            )
            model = describe_prices(model)
        result.append(model)
    return result
