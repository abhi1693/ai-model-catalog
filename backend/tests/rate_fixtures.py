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
