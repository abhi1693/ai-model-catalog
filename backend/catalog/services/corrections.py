"""Apply complete, time-limited corrections to exact public offerings."""

from datetime import date

from pydantic import TypeAdapter

from ..schemas.catalog import Offering
from ..schemas.pricing import Correction, PriceReview


def corrected(models: list[Offering], rules_json: bytes, today: date) -> list[Offering]:
    rules = TypeAdapter(list[Correction]).validate_json(rules_json)
    if not rules:
        return models
    active = {}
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
            match
            and model.access == "api"
            and (
                match.mode == "replace"
                or (model.prices is None and not model.has_rates)
            )
        ):
            model = model.model_copy(
                update={
                    "prices": match.prices,
                    "has_rates": True,
                    "details": model.details.model_copy(
                        update={"rates": [], "multipliers": []}
                    )
                    if model.details
                    else None,
                    "price_source": str(match.source),
                    "price_review": PriceReview(
                        reviewed=match.reviewed,
                        expires=match.expires,
                        reason=match.reason,
                    ),
                }
            )
        result.append(model)
    return result
