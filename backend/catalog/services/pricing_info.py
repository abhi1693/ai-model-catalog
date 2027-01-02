"""Describe the base tariff without inferring separate charges for every capability."""

from ..schemas.catalog import Offering, singular

# Exact API identities whose directory classifications are broader than the operation.
SPECIALISTS = {
    ("openai", "omni-moderation-latest"): "moderation",
    ("mistral", "mistral-moderation-2603"): "moderation",
    ("mistral", "mistral-ocr-2512"): "extraction",
    ("mistral", "mistral-ocr-4-1"): "extraction",
}

# Each group is a required part of the operation. Some operations can be
# billed on either side, e.g. speech by input characters or generated audio.
CORE = {
    "chat": (("text_input",), ("text_output",)),
    "decision": (("text_input",), ("text_output",)),
    "embedding": (("text_input", "image_input", "audio_input"),),
    "moderation": (("text_input", "request"),),
    "reranking": (("rerank", "text_input"),),
    "transcription": (("audio_input", "session"),),
    "speech": (("text_input", "audio_output"),),
    "image": (("image_output",),),
    "video": (("video_output", "video", "video_session"),),
    "realtime": (
        ("audio_input", "text_input", "session"),
        ("audio_output", "text_output", "session"),
    ),
    "extraction": (("document_input", "request", "image_input", "text_input"),),
    "audio": (("audio_output", "audio_input", "request"),),
}


def describe_prices(model: Offering) -> Offering:
    """Only the current offering's own rates count. Never combine alternative routes."""
    kind = SPECIALISTS.get((model.provider, model.upstream_id), model.model_type)
    if kind:
        kind = singular(kind)
    rates = model.current_rates
    if rates is None:
        rates = model.tariff.rates if model.tariff else []
    components = {
        r.modality if r.direction == "request" else f"{r.modality}_{r.direction}"
        for r in rates
    }
    if model.prices:
        components.update(["text_input", "text_output"])
    requirements = CORE.get(kind or "", ())
    missing = [group[0] for group in requirements if components.isdisjoint(group)]
    available = bool(components) or any(route.tariff for route in model.routes)
    status = "variable" if model.pricing_status == "variable" else "unknown"
    if available:
        variable = model.tariff and model.tariff.notes
        status = (
            "complete" if requirements and not missing and not variable else "partial"
        )
    return model.model_copy(
        update={
            "model_type": kind,
            "outputs": (
                ["embedding"]
                if kind == "embedding" and model.outputs == ["text"]
                else model.outputs
            ),
            "has_rates": available,
            "pricing_status": status,
            "variable_reason": (
                (model.variable_reason or "routing") if status == "variable" else None
            ),
            "priced_components": sorted(components),
            "missing_components": missing,
        }
    )
