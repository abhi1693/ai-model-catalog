"""Small synthetic price sheets shared by parser and integration tests."""

HEADER = """| Model | Input | Cached input | Output |
| --- | --- | --- | --- |
"""
PRICES = f"""## Generalist models
{HEADER}| [Different title](/models/current.md) | $0.7 (0.6€) /M Tokens | $0.07 (0.06€) /M Tokens | $2.1 (1.79€) /M Tokens |
| [Example](/models/not-listed.md) | $1 (0.9€) /M Tokens | - | $4 (3.4€) /M Tokens |

## OCR Models
{HEADER}| [OCR](/models/doc.md) | $4 (3.4€) /1000 Pages | - | - |

## Audio models
{HEADER}| [Recorder](/models/transcribe.md) | $0.004 (0.0034€) /Min | - | - |
| [Synthesis](/models/speak.md) | $13 (11.05€) /M Chars | - | - |

## Embedding models
{HEADER}| [Vectors](/models/vectors.md) | $0.1 (0.09€) /M Tokens | - | - |
"""

SKUS = {
    "data": [
        {
            "id": "lab/edit",
            "pricing_skus": {
                "cents_per_second_output": "28",
                "minimum_cents_per_generation": "56",
            },
        },
        {
            "id": "lab/scale",
            "pricing_skus": {
                "cents_per_megapixel_second_precise": "3.5",
                "cents_per_megapixel_second_creative": "5",
            },
        },
        {"id": "lab/unlisted", "pricing_skus": {"cents_per_second_output": "19"}},
        {
            "id": "lab/other",
            "pricing_skus": {
                "cents_per_second_output": "1",
                "unsupported_surcharge": "2",
            },
        },
    ]
}


VOICE = """### Voice Pricing
| Mode | Cost |
| --- | --- |
| Speech to Speech (grok-voice-3.0) | $0.08 / min ($4.80 / hr)<br />$0.004 / text input |
| Speech to Speech (grok-voice-2.0) — Deprecated | $0.08 / min ($4.80 / hr)<br />$0.004 / text input |
| Text to Speech | $15 / 1M chars |
"""

LYRIA_SHARED = """## Lyria 3 {#lyria-3}
*[`lyria-3-clip-preview`](/docs/models/lyria-3-clip-preview) and
[`lyria-3-pro-preview`](/docs/models/lyria-3-pro-preview)*
<table><tr><th>Feature</th><th>Free Tier</th><th>Paid Tier, per request in USD</th></tr>
<tr><td>Lyria 3 Pro Preview (Full Song)</td><td>Free</td><td>$0.08 per song</td></tr>
<tr><th>Lyria 3 Clip Preview (30s)</th><th>Free</th><th>$0.04 per song</th></tr>
<tr><td>Other feature</td><td>Free</td><td>$9 per song</td></tr>
</table>
"""

GROK_TEXT = """# Pricing
All prices are in USD.

### Text API Pricing

| Model | Context | Input / 1M tokens | Cached input / 1M tokens | Output / 1M tokens |
| --- | --- | --- | --- | --- |
| grok-a (< 200k prompt tokens) | 500k | $2 | $0.50 | $6 |
| grok-b (Beta) (≥ 256k prompt tokens) | 1M | $2 (list price $4) | $0.2 (list price $0.4) | $6 (list price $12) |
| grok-a (≥ 200k prompt tokens) | 500k | $4 | $1 | $12 |
| grok-b (Beta) (< 256k prompt tokens) | 1M | $1 (list price $2) | $0.1 (list price $0.2) | $3 (list price $6) |

Requests reaching the threshold use higher rates for all tokens in the request.

*Example Beta (`grok-b`): Promotional pricing: 50% off list price during the beta; discounted rates shown.*

### Tool invocation costs

| Tool | Tool Name | Description | Cost / 1k Calls |
| --- | --- | --- | --- |
| Web Search | `web_search` | Browse the web | $5 |
| X Search | `x_search` | Search posts | $5 / 1k posts |

## Batch API pricing

**20% off standard rates**

- grok-a

## Priority processing pricing

| | Standard | Priority |
| --- | --- | --- |
| Token pricing | Standard rates | **2x** standard rates |

## Other Fast pricing
| Prompt tokens | Input | Cached input | Output |
| --- | --- | --- | --- |
| ≥ 200k | $6.00 / 1M | $1.50 / 1M | $18.00 / 1M |

## US regional endpoint pricing

| | Global endpoint | US regional endpoint |
| --- | --- | --- |
| Token pricing | Standard rates | **1.1x** standard rates |
| Models | All models available to your team | Currently `grok-a` only |
"""

GROK_STT = "| Speech to Text | $0.10 / hr (REST), $0.20 / hr (Streaming) |\n"
GROK = GROK_TEXT + VOICE + GROK_STT
