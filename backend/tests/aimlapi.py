"""Small AI/ML API records with different endpoint, unit and Batch prices."""

import json

CHAT = "openai/chat-completions"
EMBED = "openai/embeddings"
GPT = "openai/gpt-4o"
KIMI = "moonshotai/kimi-k3.2-flash"
VECTOR = "openai/text-embedding-3-small"


def charge(
    origin: str, price: float, *, phase: str = "inference", per: int = 1000000
) -> dict[str, object]:
    return {
        "type": "charge",
        "name": "token",
        "content": "text",
        "measure": "output",
        "origin": origin,
        "phase": phase,
        "author": "model" if origin == "generated" else "user",
        "price": price,
        "per": per,
        "default": 256,
        "variable": False,
    }


def row(
    key: str,
    *units: dict[str, object],
    endpoint: str = CHAT,
    batch: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    prices: dict[str, object] = {
        "currency": "USD",
        "kind": "fixed",
        "units": list(units),
        "thresholds": [],
        "dimensions": [],
        "variants": [],
        "variable": False,
    }
    if batch is not None:
        prices["batch"] = {"units": batch, "thresholds": []}
    return {
        "id": key,
        "type": endpoint,
        "aliases": ["not-a-model-id"],
        "info": {
            "name": "Display name",
            "contextLength": 128000,
            "outputMax": None if endpoint == EMBED else 16384,
        },
        "modalities": {
            "input": ["text"] if endpoint == EMBED else ["image", "text"],
            "output": ["embedding" if endpoint == EMBED else "text"],
        },
        "pricing": prices,
    }


def body(*items: dict[str, object]) -> str:
    return json.dumps({"object": "list", "data": items})


FIXED = body(
    row(GPT, charge("generated", 999), endpoint="openai/responses/submit"),
    row(
        GPT,
        charge("provided", 2.5),
        charge("generated", 10),
        charge("cached", 1.25),
        batch=[
            charge("generated", 5),
            charge("cached", 1.25),
            charge("provided", 1.25),
        ],
    ),
    row(
        KIMI,
        charge("provided", 0.3),
        charge("cached", 0.006),
        charge("generated", 1.2),
        charge("generated", 1.25, phase="reasoning"),
    ),
    row(
        VECTOR,
        charge("provided", 0.02),
        endpoint=EMBED,
        batch=[charge("provided", 0.01)],
    ),
)

REPORTED = "tencent/hy4.1-flash"


def reported() -> dict[str, object]:
    sample = row(REPORTED, charge("provided", 0.03703), charge("generated", 0.148649))
    pricing = sample["pricing"]
    assert isinstance(pricing, dict)
    pricing.update(
        kind="variable",
        variable=True,
        billing={"source": "provider-reported", "fallback": "listed-token-estimate"},
    )
    return sample


PRICES = body(*json.loads(FIXED)["data"], reported())
