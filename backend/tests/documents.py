"""Small synthetic versions of first-party pricing tables."""

OPENAI = """Prices per 1M tokens. Short for requests with up to 272,000 input tokens, including cached input.
### Standard pricing data
| Model | Short context input | Short context output | Short context cached input | Short context 30m write | Short context 12h write | Long context input | Long context output | Long context cached input | Long context 30m write | Long context 12h write |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| example-a | $1 | $5 | $0 | $1.25 | $2.50 | $2 | $7.50 | $0.20 | $2.50 | $5 |
### Batch pricing data
#### Batch
| Model | Short context input | Short context output | Short context cached input | Short context 30m write | Short context 12h write | Long context input | Long context output | Long context cached input | Long context 30m write | Long context 12h write |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| example-a | $0.50 | $2.50 | $0 | - | - | $1 | $3.75 | $0.1 | - | - |
"""

DEEPSEEK = """Prices per 1M tokens.
| MODEL | MODEL | MODEL | sample-flash(1) |
| --- | --- | --- | --- |
| MODEL VERSION | MODEL VERSION | MODEL VERSION | Sample A |
| CONTEXT LENGTH | CONTEXT LENGTH | CONTEXT LENGTH | 1M |
| PRICING(2) | 1M INPUT TOKENS / (CACHE HIT) | OFF-PEAK | $0.05 |
| PRICING(2) | 1M INPUT TOKENS / (CACHE HIT) | PEAK | $0.10 |
| PRICING(2) | 1M INPUT TOKENS / (CACHE MISS) | OFF-PEAK | $0.5 |
| PRICING(2) | 1M INPUT TOKENS / (CACHE MISS) | PEAK | $1 |
| PRICING(2) | 1M OUTPUT TOKENS | OFF-PEAK | $2 |
| PRICING(2) | 1M OUTPUT TOKENS | PEAK | $4 |

Peak hours are 01:00 - 04:00 and 06:00 - 10:00 UTC, Monday through Friday, excluding Chinese public holidays.
"""

CLAUDE = """## Model pricing
| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |
| --- | --- | --- | --- | --- | --- |
| Claude Haiku 5.5 (for prompts up to 100,000 tokens) | $1 / MTok | $1.25 / MTok | $2 / MTok | $0.10 / MTok | $5 / MTok |
| Claude Haiku 5.5 (for prompts over 100,000 tokens) | $2 / MTok | $2.5 / MTok | $4 / MTok | $0.20 / MTok | $10 / MTok |
| Claude Hypothetical 9 | $1 / MTok | $1.25 / MTok | $2 / MTok | $0.10 / MTok | $5 / MTok |
### Data residency pricing
For Claude 4.6 and later models, specifying US-only inference through the `inference_geo` parameter incurs a 1.1x multiplier on all token rates.
### Batch processing
The Batch API allows asynchronous processing of large volumes of requests with a 50 percent discount on both input and output tokens.
On the Claude API, web search costs **$10 USD per 1,000 searches**.
"""

TOGETHER = r"""## Chat models
| Organization | Model name | API model string | Context length | Input pricing (per 1M tokens) | Cached input pricing (per 1M tokens) | Output pricing (per 1M tokens) |
| :- | :- | :- | :- | :- | :- | :- |
| Sample | Example | lab/Case-Sensitive | 32768 | \$1.50 | - | \$3.00 |
"""

GROQ = """| MODEL ID | SPEED (T/SEC) | PRICE PER 1M TOKENS | RATE LIMITS | CONTEXT WINDOW | MAX COMPLETION TOKENS |
| --- | --- | --- | --- | --- | --- |
| [Text](/docs/model/lab/t)lab/t | 123 | $1 input$3 output | - | 32,768 | 4,096 |
| [Audio](/docs/model/voice)voice | - | $0.36 per hour | - | - | - |
| [Restricted](/docs/model/private)Enterpriseprivate | - | ContactSales | - | - | - |
"""


def gemini_table(
    name: str,
    incoming: str,
    outgoing: str,
    cache: str,
    search: str = "Not available",
    maps: str | None = None,
) -> str:
    rows: list[tuple[str, str]] = [
        ("Feature", "Paid Tier, per 1M tokens in USD"),
        ("Input price", incoming),
        ("Output price (including thinking tokens)", outgoing),
        ("Context caching price", cache),
        ("Grounding with Google Search*", search),
    ]
    if maps:
        rows.append(("Grounding with Google Maps", maps))
    return (
        name
        + "\n\n<table>"
        + "".join(
            f"<tr><th>{label}</th><td>Free</td><td>{value}</td></tr>"
            for label, value in rows
        )
        + "</table>\n"
    )


GEMINI = (
    """Starting January 12, 2027, cache writes on all Gemini 4 models cost 1.25x your service tier's base input rate.
## Gemini Carbon {#gemini-4-carbon}

*[`gemini-4-carbon`](/docs/models/gemini-4-carbon)*

"""
    + gemini_table(
        "Standard",
        "$4",
        "$20",
        "$0.2 Implicit caching only (explicit caching is not supported).",
        "5,000 free search queries per month (shared), then $14 per 1,000 search queries",
        "5,000 requests per month (free, shared across all Gemini 3 and newer models), then $14 / 1,000 search queries.",
    )
    + gemini_table(
        "Flex",
        "$2",
        "$10",
        "$0.1 Implicit caching only (explicit caching is not supported).",
    )
)

OPENAI_MEDIA = """Prices per 1M tokens unless noted.

Images

Standard
### Grouped Pricing Table data
| Model | Modality | Input | Output | Cached input |
| --- | --- | --- | --- | --- |
| gpt-image-2 | Image | $8 | $30 | $2 |
| gpt-image-2 | Text | $5 | - | $1 |

Cached input rates for GPT Image 2 and GPT-Image-2.5 only apply to images generated with the Responses API.

Batch
### Grouped Pricing Table data
| Model | Modality | Input | Output | Cached input |
| --- | --- | --- | --- | --- |
| gpt-image-2 | Image | $4 | $15 | $1 |
| gpt-image-2 | Text | $2.5 | - | $0.5 |

GPT-Live
### Pricing Table data
| Model | Active audio | Active audio and video | Standby |
| --- | --- | --- | --- |
| live-test | $0.05 / minute | $0.07 / minute | $0.02 / minute |

GPT-Live bills sessions per second.

GPT-Realtime
### Grouped Pricing Table data
| Model | Modality | Input | Output | Cached input |
| --- | --- | --- | --- | --- |
| audio-test | Audio | $10 | $20 | $1 |
| audio-test | Text | $1 | $5 | $0.5 |

Speech and transcription
### Grouped Pricing Table data
| Model | Use case | Audio input | Text input | Text output | Estimated cost |
| --- | --- | --- | --- | --- | --- |
| speech-a | Transcription | $6 | $2.5 | $10 | $0.006 / minute |
| speech-b | Transcription | - | - | - | $0.006 / minute |

### Grouped Pricing Table data
| Model | Modality | Input | Output | Estimated cost |
| --- | --- | --- | --- | --- |
| tts-test | Text | $15 / 1M characters | - | - |

Standard
### Grouped Pricing Table data
| Category | Model | Input | Output | Cached input | 30m write | 12h write |
| --- | --- | --- | --- | --- | --- | --- |
| Embedding | embed-test | $0.02 | - | - | - | - |
"""


def promotion(model: str) -> str:
    tables = OPENAI.replace("example-a", model)
    top, rest = tables.split("### Batch pricing data")
    fast = top[top.index("### Standard") :].replace("Standard", "Ultrafast")
    fast = fast.replace(
        "| $1 | $5 | $0 | $1.25 | $2.50 | $2 | $7.50 | $0.20 | $2.50 | $5 |",
        "| $3 | $15 | $0 | $3.75 | $7.50 | $6 | $22.50 | $0.60 | $7.50 | $15 |",
    )
    terms = """
Promotional Ultrafast pricing for GPT-6.2 Astra and Sol ends February 28, 2027 (Pacific time). Starting March 1, Ultrafast costs 6× the Standard rate for these models.
For GPT‑6.3 Astra, GPT‑6.2 Astra, GPT‑6.2 Sol, GPT‑6.1 Terra, and GPT‑6 Luna, model token rates for [eligible background requests](https://example.org) are 30% below Standard for the 2‑hour completion window and 40% below Standard for the 8‑hour completion window.
### Batch pricing data
"""
    return top + "\n" + fast + terms + rest


def dated(price: int, unit: str = "") -> str:
    return f"${price}{unit} through January 31, 2027. ${price * 2}{unit} starting February 1, 2027."


DATED = (
    """## Gemini Example {#gemini-example}

*[`gemini-example`](/docs/models/gemini-example)*

"""
    + gemini_table(
        "Standard",
        dated(3),
        dated(9),
        dated(1) + " " + dated(2, " / 1,000,000 tokens per hour (storage price)"),
    )
    + gemini_table(
        "Priority",
        dated(6),
        dated(18),
        dated(2) + " " + dated(4, " / 1,000,000 tokens per hour (storage price)"),
    )
)


def multimodal() -> str:
    """Token and grounded prompt groups for the responsive pricing tables."""
    card = """## Gemini 2.5 Flash Lite {#gemini-2.5-flash-lite}

*[`gemini-2.5-flash-lite`](/docs/models/gemini-2.5-flash-lite)*

"""
    for tier, price in [
        ("Standard", "$0.10"),
        ("Batch", "$0.05"),
        ("Flex", "$0.05"),
        ("Priority", "$0.18"),
    ]:
        card += gemini_table(
            tier,
            price + " (text / image / video) $0.30 (audio)",
            "$0.40",
            "$0.01 (text / image / video) $0.03 (audio) $1 / 1,000,000 tokens per hour (storage price)",
            "1,500 RPD (free, shared), then $35 / 1,000 grounded prompts",
            (
                "1,500 RPD (free, shared), then $25 / 1,000 grounded prompts"
                if tier == "Standard"
                else None
            ),
        )
    return card
