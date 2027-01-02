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


def worker_card(task: str, key: str, price: str) -> str:
    return f"""
---

# Same display name

{task} • Example

Model ID

`{key}` Copy

| Model Info | |
| --- | --- |
| Unit Pricing | {price} |
"""


WORKERS = (
    worker_card(
        "Text Generation",
        "@cf/lab/Pro",
        "$1.40 per M input tokens, $4.40 per M output tokens, $0.26 per M cached input tokens",
    )
    + worker_card("Text Embeddings", "@cf/lab/embed", "$0.0666 per M input tokens")
    + worker_card("Text-to-Speech", "@cf/lab/speak", "$0.015 per 1k characters")
    + worker_card(
        "Automatic Speech Recognition",
        "@cf/lab/hear",
        "$0.0052 per audio minute, $0.0092 per audio minute (websocket)",
    )
)


def image_card(model: str) -> str:
    return worker_card("Text-to-Image", model, "See pricing").replace(
        "Unit Pricing", "More information"
    )


KLEIN_4 = "@cf/black-forest-labs/flux-2-klein-4b"
KLEIN_9 = "@cf/black-forest-labs/flux-2-klein-9b"
KLEIN_CARDS = image_card(KLEIN_4) + image_card(KLEIN_9)
WORKERS_IMAGES = f"""{KLEIN_CARDS}
---

## Image model pricing

| Model | Price in Tokens | Price in Neurons |
| --- | --- | --- |
| @cf/lab/tiles | $0.25 per step | 5 neurons per step |
| {KLEIN_4} | $0.001146 per first MP (1024x1024) <br> $0.001146 per subsequent MP <br> $0.000236 per input image MP | other units |
| {KLEIN_9} | $0.015 per first MP (1024x1024) <br> $0.002 per subsequent MP <br> $0.002 per input image MP | other units |

For `{KLEIN_4}` and `{KLEIN_9}`, output has a 1 MP minimum. Output above 1 MP and input images are billed proportionally per MP.
"""


SCHNELL = "@cf/black-forest-labs/flux-1-schnell"
FLUX_DEV = "@cf/black-forest-labs/flux-2-dev"
LUCID = "@cf/leonardo/lucid-origin"
PHOENIX = "@cf/leonardo/phoenix-1.0"
TILE_CARDS = (
    image_card(SCHNELL)
    + image_card(FLUX_DEV)
    + worker_card(
        "Text-to-Image", LUCID, "$0.007 per 512 by 512 tile, $0.000132 per step"
    )
    + worker_card(
        "Text-to-Image", PHOENIX, "$0.00583 per 512 by 512 tile, $0.00011 per step"
    )
)
TILE_PRICES = f"""| {SCHNELL} | $0.0000528 per 512x512 tile <br> $0.0001056 per step | alternate |
| {FLUX_DEV} | $0.00021 per input 512x512 tile, per step <br> $0.00041 per output 512x512 tile, per step | alternate |
| {LUCID} | $0.006996 per 512x512 tile <br> $0.000132 per step | alternate |
| {PHOENIX} | $0.005830 per 512x512 tile <br> $0.000110 per step | alternate |
"""
WORKERS_ALL = (
    WORKERS
    + TILE_CARDS
    + WORKERS_IMAGES.replace("| @cf/lab/tiles", TILE_PRICES + "| @cf/lab/tiles")
)

ZAI = r"""
# Pricing

> All prices are in USD.

### Latest Models

Prices per 1M tokens.

| Model | Input | Cached Input | Cached Input Storage | Output |
| :- | :- | :- | :- | :- |
| GLM-5.4 | \$1.4 | \$0.26 | Limited-time Free | \$4.4 |

### Image Generation Models

Prices per image.

| Model | Price |
| :- | :- |
| GLM-Image | \$0.015 |

> [accordion] Other Pricing
>
> ### Text Models
>
> Prices per 1M tokens.
>
> | Model | Input | Cached Input | Cached Input Storage | Output |
> | :- | :- | :- | :- | :- |
> | GLM-4.7-Flash | Free | Free | Free | Free |
>
> ### Vision Models
>
> Prices per 1M tokens.
>
> | Model | Input | Cached Input | Cached Input Storage | Output |
> | :- | :- | :- | :- | :- |
> | GLM-OCR | \$0.03 | \\ | \\ | \$0.03 |
>
> ### Image Generation Models
>
> Prices per image.
>
> | Model | Price |
> | :- | :- |
> | CogView-4 | \$0.01 |
"""

_MINIMAX_TOKENS = r"""| **Model** | **Input** \$ / M tokens | **Output** \$ / M tokens | **Prompt caching Read** \$ / M tokens |
| :- | :-: | :-: | :-: |
"""
_MINIMAX_AUDIO = """| **API** | **Model** | **Price** |
| :- | :- | :- |
"""

MINIMAX = rf"""
### Official Models

{_MINIMAX_TOKENS}| **MiniMax-M4** | $0.80 | $3.10 | $0.05 |
| **MiniMax-M4** US Hosting (by partners) | $1.20 | $4.65 | $0.075 |
| **MiniMax-M3.1-Flash** | $0.15 | $0.60 | $0.015 |

### Third-Party Models

{_MINIMAX_TOKENS}| **DeepSeek-Flash** (Peak) | $0.30 | $1.20 | $0.006 |
| **DeepSeek-Flash** (Off-peak) | $0.15 | $0.60 | $0.003 |

Peak is 01:00–04:00 and 06:00–10:00 UTC Monday through Friday (excluding Chinese public holidays), and all other hours are Off-peak.

> > [tab] Standard
> >
> > {_MINIMAX_TOKENS}| **MiniMax-M3** ≤ 512k input tokens Permanent 50% off | ~~$0.60~~ $0.30 | ~~$2.40~~ $1.20 | ~~$0.12~~ $0.06 |
> > | **MiniMax-M3** > 512k input tokens\* Permanent 50% off | ~~$1.20~~ $0.60 | ~~$4.80~~ $2.40 | ~~$0.24~~ $0.12 |

> > [tab] Priority\*
> >
> > {_MINIMAX_TOKENS}| **MiniMax-M3** ≤ 512k input tokens Permanent 50% off | $0.45 | $1.80 | $0.09 |
> > | **MiniMax-M3** > 512k input tokens Permanent 50% off | $0.90 | $3.60 | $0.18 |

### Automatic Speech Recognition

{_MINIMAX_AUDIO}| Speech to Text | asr-1.0 | $0.38 / hour |

### Text to Speech

{_MINIMAX_AUDIO}| Synchronous Text to Speech | speech-2.8-hd | $100 / M characters |
| Async Text to Speech | speech-2.8-hd | $100 / M characters |

> [accordion] Legacy Models
>
> {_MINIMAX_AUDIO}| Synchronous Text to Speech | speech-02-hd / speech-2.6-hd | $100 / M characters |

## Video

| Model | Resolution | Price |
| :- | :- | :- |
| sample | 720p | $0.10 |

## Server Tools&#x20;

| Server Tool | Description | Price |
| :- | :- | :- |
| other_tool | Example | $0.40 / request |
| **web\_search** | Search | $0.01 / request |
"""

VOYAGE = r"""
# Text Embeddings

| Model | Price per thousand tokens | Price per million tokens | Number of free tokens |
| --- | --- | --- | --- |
| `voyage-4` | $0.00006 | $0.06 | 200 million |
| `voyage-law-2`<br />`voyage-finance-2` | $0.00012 | $0.12 | 50 million |

# Multimodal Embeddings

| Model | Price per million tokens | Price per billion pixels | Number of free tokens and pixels |
| --- | --- | --- | --- |
| `voyage-multimodal-3.5` | $0.12 | $0.60 | 200M and 150B |

Images with fewer than 50,000 pixels are charged as a 50,000-pixel image.
Images containing over 2 million pixels are charged as 2 million-pixel images.

| Image resolution | Number of pixels | Price per image | Price per thousand images |
| --- | --- | --- | --- |
| 200px x 200px | 40,000 | $0.00003 | $0.03 |

# Rerankers

| Model | Price per thousand tokens | Price per million tokens | Estimated price per request\* | Number of free tokens |
| --- | --- | --- | --- | --- |
| `rerank-3` | $0.00005 | $0.05 | $0.0025 | 200 million |

# Batch and Files API

The Batch API offers a **33% discount** compared to our standard endpoints.

## Older models

| Model | Price per thousand tokens | Price per million tokens |
| --- | --- | --- |
| `voyage-3-lite`<br />`rerank-2.5-lite` | $0.00002 | $0.02 |
| `voyage-01`<br />`voyage-2` | $0.0001 | $0.1 |
"""

XIAOMI = """
- Billing Unit: China：RMB / M tokens; Overseas: dollar / M tokens
- Cache Write: Limited-time Free

### Domestic Pricing of the Model

<table><tbody><tr><td>`mimo-v2.6-pro`</td><td>¥3</td></tr></tbody></table>

### Overseas Pricing of the Model

**Language Models**

<table>
<thead><tr>
<th>**Inference Type**</th><th>**Model Name**</th>
<th>**Input (Cache Hit)**</th><th>**Input (Cache Miss)**</th><th>**Output**</th>
</tr></thead>
<tbody>
<tr><td rowspan="2"><span>**Real-time API**</span></td>
<td>`mimo-v2.6-pro`</td><td>$0.0036</td><td>$0.435</td><td>$0.87</td></tr>
<tr><td>`mimo-v2.6-pro-ultraspeed`</td><td>$0.036</td><td>$4.35</td><td>$8.70</td></tr>
<tr><td>**Batch API**</td>
<td>`mimo-v2.6-pro`</td><td>$0.0018</td><td>$0.2175</td><td>$0.435</td></tr>
</tbody></table>

**ASR Series**

<table>
<thead><tr><th>**Model Name**</th><th>**Input audio duration**</th></tr></thead>
<tbody><tr><td>`mimo-v2.5-asr`</td><td>$0.074 /h</td></tr></tbody>
</table>

**TTS Series**

Free for a limited time: `mimo-v2.5-tts`, `mimo-v2.5-tts-voiceclone`

### Pricing for Web Search Plugins

<table>
<thead><tr><th>**Service Item**</th><th>**Price**</th><th>**Description**</th></tr></thead>
<tbody>
<tr><td>Domestic Internet Connectivity Service</td><td>¥16 /1000 times</td><td>Domestic</td></tr>
<tr><td>Overseas Internet Connectivity Service</td><td>$5 /1000 times</td><td>Overseas</td></tr>
</tbody>
</table>
"""

MORPH = """{"data": [
  {
    "schema_version": "2.4", "id": "morph-glm53-744b", "name": "Morph: GLM",
    "openrouter": {"slug": "z-ai/glm-5.3"}, "is_ready": true,
    "input_modalities": [
      {"type": "text", "supported_inputs": {"max_context_length": {"value": 1048576, "unit": "token"}},
       "pricing": [
         {"type": "cached_prompt", "unit": "token", "cost_usd": "0.000000312", "implicit": true},
         {"type": "prompt", "unit": "token", "cost_usd": "0.00000168"},
         {"type": "cache_write", "unit": "token", "cost_usd": "0", "implicit": true}
       ]}
    ],
    "output_modalities": [
      {"type": "text", "max_length": {"value": 131072, "unit": "token"},
       "pricing": [{"type": "completion", "unit": "token", "cost_usd": "0.00000528"}]}
    ]
  },
  {
    "schema_version": "2.4", "id": "morph-v3-fast", "name": "Morph: v3 Fast",
    "input_modalities": [{"type": "text", "pricing": [
      {"type": "prompt", "unit": "token", "cost_usd": "0.0000008"}]}],
    "output_modalities": [{"type": "text", "pricing": [
      {"type": "completion", "unit": "token", "cost_usd": "0.0000012"}]}]
  },
  {
    "schema_version": "2.4", "id": "reflex", "name": "Morph: Reflex",
    "input_modalities": [{"type": "text", "pricing": [
      {"type": "prompt", "unit": "token", "cost_usd": "0.000000042"}]}, {"type": "image"}],
    "output_modalities": [{"type": "decisions"}]
  },
  {
    "schema_version": "2.4", "id": "morph-transcribe", "name": "Morph: Transcribe",
    "input_modalities": [{"type": "audio", "pricing": [
      {"type": "prompt", "unit": "token", "cost_usd": "0.00005"}]}],
    "output_modalities": [{"type": "transcription"}]
  }
]}"""

MORPH_SPEECH = r"""
## Usage and billing

Audio bills as input tokens at 12.5 tokens per second of audio, rounded up: 45,000 per audio hour, metered every 80 ms with no minimum. Output tokens are free.

| Model | Per 1M input tokens | Per audio hour | Per audio minute |
| :- | :- | :- | :- |
| `morph-transcribe` | \$4.00 | \$0.18 | \$0.003 |
| `morph-transcribe-live` | \$4.40 | \$0.198 | \$0.0033 |
"""

SAMBANOVA = """{
    "object": "list",
    "data": [
        {"object": "model", "id": "GLM-5.3", "context_length": 131072,
         "max_completion_tokens": 131072,
         "pricing": {"prompt": "0.00000280", "completion": "0.00000880",
                     "input_cache_read": "0.00000014", "input_cache_write": "0.00000000"}},
        {"object": "model", "id": "gemma-4-31B-it",
         "pricing": {"prompt": "0.00000038", "completion": "0.00000115"}}
    ]
}"""


INFERENCE_APIS = """{
  "object":"list","docs":"https://inferenceapis.com/llms.txt",
  "data":[
    {"id":"gpt-oss-120b","object":"model","owned_by":"inferenceapis",
     "type":"chat","canonical":"openai/gpt-oss-120b"},
    {"id":"openai/gpt-oss-120b","object":"model","owned_by":"inferenceapis",
     "type":"chat","canonical":"openai/gpt-oss-120b","aliases":["gpt-oss-120b"],
     "pricing":{"input":0.05,"output":0.22,"cached_input":0.025,"unit":"USD per 1M tokens"},
     "context_length":131072,"capabilities":{"tools":true,"vision":false,"reasoning":true}},
    {"id":"Qwen/Qwen3-VL","object":"model","owned_by":"inferenceapis",
     "type":"chat","canonical":"Qwen/Qwen3-VL","aliases":[],
     "pricing":{"input":0.4,"output":1.3,"unit":"USD per 1M tokens"},
     "capabilities":{"vision":true,"reasoning":false}},
    {"id":"BAAI/bge-m3","object":"model","owned_by":"inferenceapis",
     "type":"embedding","canonical":"BAAI/bge-m3","aliases":[],"context_length":8192,
     "pricing":{"price":0.02,"unit":"USD per 1M tokens"}},
    {"id":"Qwen/Qwen3-Reranker-8B","object":"model","owned_by":"inferenceapis",
     "type":"rerank","canonical":"Qwen/Qwen3-Reranker-8B","aliases":[],
     "pricing":{"price":0.07,"unit":"USD per 1M tokens"}},
    {"id":"hexgrad/Kokoro-82M","object":"model","owned_by":"inferenceapis",
     "type":"tts","canonical":"hexgrad/Kokoro-82M","aliases":[],
     "pricing":{"price":4.8,"unit":"USD per 1M characters"}},
    {"id":"openai/whisper-large-v3","object":"model","owned_by":"inferenceapis",
     "type":"stt","canonical":"openai/whisper-large-v3","aliases":[],
     "capabilities":{"diarization":true,"word_timestamps":true},
     "pricing":{"price":0.001,"unit":"USD per audio minute"}}
  ]
}"""

ABLITERATION = r"""
## Per-token rates

Rates are per 1M tokens in USD.

| Model | Input / 1M | Cached input / 1M | Output / 1M |
| - | - | - | - |
| **Display label**arlen-1 | \$3.00 | \$0.30 | \$10.00 |
| **Display label**abliterated-model-large-flash-v2 | \$1.00 | \$0.10 | \$2.00 |
| **Older**!abliterated-model-large | \$3.00 | \$0.30 | \$5.00 |

**Deprecated**

The `arlen-1` model is available only in the Global region.

## Web search and web fetch

Each billable [web search](https://docs.abliteration.ai/search.md) or [web fetch](https://docs.abliteration.ai/fetch.md) call costs \$0.008 in addition to token charges.

## Prompt caching

Reused tokens cost **10% of the model's standard input rate**. **Cache creation** (new prefix) is charged at the standard input rate — there's no cache-write premium. Output tokens are always billed at the standard rate.

## Monthly plans

| Plan | Monthly price |
| - | - |
| Developer | \$20 |
"""

OPENINFER = """
{"data":{"publicPricing":[
    {"contextLength":1048576,"name":"GLM-5.3-Flash-FP4","prices":[
        {"currency":"USD","sku":"completion","unitPrice":"0.22","unitSize":1000000},
        {"currency":"USD","sku":"prompt","unitPrice":"0.07","unitSize":1000000}
    ],"slug":"@oi/GLM-5.3-Flash","type":"text_gen"},
    {"contextLength":4096,"name":"Z-Image Turbo","prices":[
        {"currency":"USD","sku":"image","unitPrice":"0.0035","unitSize":1}
    ],"slug":"z-image","type":"image_gen"}
]}}
"""

CORALBRICKS = """{
  "source":"dynamodb",
  "models":[
    {"slug":"deepseek-v4.1-flash-fast","name":"DeepSeek V4.1 Flash Fast",
     "type":"chat","baseModel":"deepseek-ai/DeepSeek-V4.1-Flash",
     "products":{"tokenApi":true,"privateEndpoint":true},
     "inputPerM":0.22,"outputPerM":0.9,"cacheReadPerM":0.0045,"cacheWritePerM":0,
     "openRouter":{"inputPerM":0.3,"outputPerM":1.2,"cachedPerM":0.006},
     "deprecatedSlugs":["deepseek-v4.1-flash-fast-fp4"]},
    {"slug":"deepseek-v4.1-flash-value","name":"DeepSeek V4.1 Flash Value",
     "type":"chat","baseModel":"deepseek-ai/DeepSeek-V4.1-Flash",
     "products":{"tokenApi":true,"privateEndpoint":false},
     "inputPerM":0.0037,"outputPerM":0.1615,"cacheReadPerM":0.00165,"cacheWritePerM":0,
     "flex":{"discountBps":4600,"inputPerM":0.001998,"cacheReadPerM":0.000891,"outputPerM":0.08721}},
    {"slug":"clef-2","name":"Clef 2","type":"decision","products":{"tokenApi":true},
     "inputPerM":0.06,"outputPerM":0,"cacheReadPerM":0.06,"cacheWritePerM":0},
    {"slug":"qwen3-tts","name":"Qwen3-TTS","type":"speech","unit":"per_1m_chars",
     "products":{"tokenApi":true},"inputPerM":12.857142,"outputPerM":0,"cacheReadPerM":0,"cacheWritePerM":0},
    {"slug":"qwen3-asr-1.7b-value","name":"Qwen3-ASR 1.7B Value",
     "type":"transcription","unit":"per_1m_sec","products":{"tokenApi":true},
     "inputPerM":1.875,"outputPerM":0,"cacheReadPerM":0,"cacheWritePerM":0}
  ]
}"""

KIMI_COLUMNS = """columns={[
{ title: "Model", width: "25%" },
{ title: "Input", width: "15%" },
{ title: "Output", width: "15%" },
{ title: <Tooltip tip="Hit">Cached Input</Tooltip>, width: "15%" },
{ title: <Tooltip tip="Short">5m writes</Tooltip>, width: "15%" },
{ title: <Tooltip tip="Long">1h writes</Tooltip>, width: "15%" },
]}"""

KIMI = """## K3 Series Models

Source: https://platform.kimi.ai/docs/pricing/chat#k3-series-models
Path: /pricing/chat

<DocTable
COLUMNS
  rows={[
[<a href="/guide/kimi-k3-2-flash-quickstart">kimi-k3.2-flash</a>, "$0.30 / MTok", "$1.20 / MTok", "$0.006 / MTok", "$0.30 / MTok", "$0.60 / MTok"],
[<a href="/guide/kimi-k3-1-pro-quickstart">kimi-k3.1-pro</a>, "$2.00 / MTok", "$10.00 / MTok", "$0.20 / MTok", "$2.00 / MTok", "$4.00 / MTok"],
[<a href="/guide/kimi-k3-quickstart">kimi-k3</a>, "$3.00 / MTok", "$15.00 / MTok", "$0.30 / MTok", "$3.00 / MTok", "$6.00 / MTok"],
]}
/>

## Other

Source: https://platform.kimi.ai/docs/guide/other
Path: /guide/other

[<a href="/guide/kimi-k3-quickstart">kimi-k3</a>, "$1 / MTok"],

## Product Pricing

Source: https://platform.kimi.ai/docs/pricing/batch#product-pricing
Path: /pricing/batch

Batch API inference costs **60%** of the standard model price.

<DocTable
COLUMNS
  rows={[
[<a href="/guide/kimi-k3-1-pro-quickstart">kimi-k3.1-pro</a>, "$1.20 / MTok", "$6.00 / MTok", "$0.12 / MTok", "$1.20 / MTok", "$2.40 / MTok"],
[<a href="/guide/kimi-k3-quickstart">kimi-k3</a>, "$1.80 / MTok", "$9.00 / MTok", "$0.18 / MTok", "$1.80 / MTok", "$3.60 / MTok"],
["kimi-k2.6", "$0.57 / MTok", "$2.40 / MTok", "$0.10 / MTok", "—", "—"],
]}
/>
1 MTok = 1,000,000 tokens.

## WebSearch Pricing

Source: https://platform.kimi.ai/docs/pricing/websearch
Path: /pricing/websearch
<DocTable
  rows={[
["Web Search Basic", <><code>POST /v1/tools/search</code></>, <>{"$"}0.002 / call</>, <>On success</>],
["Responses API (web_search tool)", <>Use <code>POST /v1/responses</code></>, <>{"$"}0.005 / call</>, <>When executed</>],
]}
/>
""".replace("COLUMNS", KIMI_COLUMNS)


FIREWORKS = r"""
## Text and vision models

Prices are **input / cached input / output** (USD per 1M tokens).

| Model | Standard | Priority | Spot |
| - | - | - | - |
| [Kimi K3.2 Flash](https://app.fireworks.ai/models/fireworks/kimi-k3p2-flash) | \$0.30 / \$0.006 / \$1.20 | \$0.45 / \$0.009 / \$1.80 | \$0.15 / \$0.003 / \$0.60 |
| [Kimi K3.2 Flash Flex](https://app.fireworks.ai/models/fireworks/kimi-k3p2-flash) | \$0.15 / \$0.00 / \$0.60 | — | — |
| [GLM 5.3 Flash](https://app.fireworks.ai/models/fireworks/glm-5p3-flash) | $0.15 / $0.03 / $0.50 | $0.1875 / $0.0375 / $0.625 | $0.075 / $0.015 / $0.25 |
| [GLM 5.3 Flash (US)](https://app.fireworks.ai/models/fireworks/glm-5p3-flash) | $0.225 / $0.045 / $0.75 | $0.28125 / $0.05625 / $0.9375 | $0.1125 / $0.0225 / $0.375 |
| [GLM 5.3 Flash Ultra-fast (Preview)](https://app.fireworks.ai/models/fireworks/glm-5p3-flash) | $0.375 / $0.075 / $1.25 | — | — |
| [GLM 5.3](https://app.fireworks.ai/models/fireworks/glm-5p3) | $1.4 / $0.26 / $4.4 | $1.75 / $0.325 / $5.5 | $0.7 / $0.13 / $2.2 |
| [GLM 5.3 Fast](https://app.fireworks.ai/models/fireworks/glm-5p3) | $2.10 / $0.39 / $6.60 | — | — |
| [GLM 5.3 Flex](https://app.fireworks.ai/models/fireworks/glm-5p3) | $0.70 / $0.13 / $2.20 | — | $0.35 / $0.065 / $1.10 |

Kimi K3.2 Flash Flex cached input is free (\$0.00 per 1M tokens) through January 31, 2027, then returns to \$0.003 per 1M tokens. This applies only to Flex, not Standard or Spot.

## Specialized Model Inference on Serverless

| Model | Standard | Priority |
| - | - | - |
| [Other](https://app.fireworks.ai/models/fireworks/other) | $3 / $0.3 / $15 | — |

## Decision models

| Model | Standard | Priority |
| - | - | - |
| [Rune 26B-A4B](https://app.fireworks.ai/models/fireworks/rune) | $0.042 / $0.0084 / $0.00 | — |

Call it with `model: "accounts/fireworks/models/rune"` for decisions.
"""


META = """
# Pricing and rate limits

## Pricing modes

Contributor applies to Muse Code. Removed: `muse-spark-1.2-contributor`.
[Muse Realtime Voice](https://dev.meta.ai/docs/muse-realtime-voice)

## Model pricing

### Muse Wonder

Model: `muse-wonder-1.0`.

| Usage | Standard mode (per 1M tokens) |
| - | - |
| Cached input | $0.20 |
| Input | $4.00 |
| Output | $20.00 |

### Muse Spark

Models: `muse-spark-1.3`, `muse-spark-1.2`, and `muse-spark-1.1`, in Standard mode.

| Usage | Standard mode (per 1M tokens) |
| - | - |
| Input | $1.25 |
| Output | $4.25 |
| Cached input | $0.15 |

### Muse Ember

Models: `muse-ember-1.1` and `muse-ember-1.0`, in Standard mode only.

Muse Ember 1.1 (`muse-ember-1.1`) rates:

| Usage | Standard mode (per 1M tokens) |
| - | - |
| Cached input | $0.002 |
| Input | $0.07 |
| Output | $0.35 |

Muse Ember 1.0 (`muse-ember-1.0`) has two price tiers, cached tokens included. Long-context rates in full.

| Usage | Up to 200K input tokens (per 1M tokens) | Over 200K input tokens (per 1M tokens) |
| - | - | - |
| Cached input | $0.004 | $0.012 |
| Input | $0.10 | $0.30 |
| Output | $0.50 | $1.50 |

### Token pricing notes

- **Web search grounding**: **$2.50 per 1,000 search queries**, plus tokens.

### Muse Image

| Model | Usage | Price |
| - | - | - |
| `muse-image-2.0` | Generated image | $0.01 per image |
| `muse-image-1.0` | Generated image | $0.01 per image |

### Muse Video

Model: `muse-video-2.0`.

| Usage | Price |
| - | - |
| Generated video | $0.08 per second |
| Input video | $0.07 per second |

### Muse Voice Transcribe

| Usage | Price |
| - | - |
| Audio processed | $0.18 per hour |

### Muse Realtime Voice

| Usage | Price |
| - | - |
| Session time | $0.02 per minute |

### Segment Anything Model 3.1

| Usage | Price |
| - | - |
| Video segmentation | $0.20 per 1,000 frames |

## Rate limits

| Model | Requests per minute (RPM) |
| - | - |
| `muse-voice-transcribe-1.0` | None |
| `sam-3.1` | 3000 |
"""


CHUTES = """
{"object":"list","data":[
  {"id":"deepseek-ai/DeepSeek-V4.1-Flash-1214-TEE","object":"model",
   "root":"deepseek-ai/DeepSeek-V4.1-Flash-1214","openrouter":{"slug":"deepseek/flash"},
   "price":{"input":{"usd":0.65,"tao":0.003},"output":{"usd":3.35},"input_cache_read":{"usd":0.006500000000000006}},
   "pricing":{"prompt":0.65,"completion":3.35,"input_cache_read":0.006500000000000006},
   "context_length":131072,"max_model_len":262144,"max_output_length":65536,
   "input_modalities":["text","image"],"output_modalities":["text"],"discount_to_user":0},
  {"id":"deepseek-ai/DeepSeek-V4.1-Flash-1214","object":"model",
   "price":{"input":{"usd":0.2},"output":{"usd":0.8},"input_cache_read":{"usd":0.005}},
   "pricing":{"prompt":0.2,"completion":0.8,"input_cache_read":0.005},
   "context_length":262144,"max_output_length":131072,
   "input_modalities":["text"],"output_modalities":["text"]}
]}
"""

PRIME = """
{"object":"list","data":[
  {"object":"model","id":"PrimeIntellect/INTELLECT-4","serving":"hosted",
   "display_name":"INTELLECT-4",
   "specs":{"context_window":1048576,"max_output_tokens":131072,
            "modalities":{"input":["text"],"output":["text"]},"supports_reasoning":true},
   "pricing":{"input_usd_per_mtok":0.1,"output_usd_per_mtok":0.4,
              "cache_read_usd_per_mtok":0.01,"cache_write_usd_per_mtok":0.1,"effective_at":null}},
  {"object":"model","id":"PrimeIntellect/INTELLECT-4-free","serving":"hosted","is_free":true,
   "specs":{"context_window":1048576,"max_output_tokens":131072,
            "modalities":{"input":["text"],"output":["text"]},"supports_reasoning":true},
   "pricing":{"input_usd_per_mtok":0,"output_usd_per_mtok":0,
              "cache_read_usd_per_mtok":0,"cache_write_usd_per_mtok":0}},
  {"object":"model","id":"ricursiveai/ripple-65b-preview","serving":"gateway","specs":null,
   "pricing":{"input_usd_per_mtok":0.2,"output_usd_per_mtok":0.6,
              "cache_read_usd_per_mtok":null,"cache_write_usd_per_mtok":null}},
  {"object":"model","id":"cloudflare/clef","serving":"hosted",
   "specs":{"context_window":65536,"max_output_tokens":null,
            "modalities":{"input":["text","image"],"output":["decisions"]},"supports_reasoning":false},
   "pricing":{"input_usd_per_mtok":0.24,"output_usd_per_mtok":0,
              "cache_read_usd_per_mtok":0.024,"cache_write_usd_per_mtok":0.24}},
  {"object":"model","id":"qwen/qwen3-reranker-8b","serving":"hosted",
   "specs":{"context_window":32768,"max_output_tokens":0,
            "modalities":{"input":["text"],"output":["rerank"]},"supports_reasoning":false},
   "pricing":{"input_usd_per_mtok":0.2,"output_usd_per_mtok":0,
              "cache_read_usd_per_mtok":null,"cache_write_usd_per_mtok":null}},
  {"object":"model","id":"qwen/qwen3-embedding-8b","serving":"hosted",
   "specs":{"context_window":32768,"max_output_tokens":0,
            "modalities":{"input":["text"],"output":["embeddings"]},"supports_reasoning":false},
   "pricing":{"input_usd_per_mtok":0.01,"output_usd_per_mtok":0,
              "cache_read_usd_per_mtok":null,"cache_write_usd_per_mtok":null}},
  {"object":"model","id":"qwen/qwen3-asr-1.7b","serving":"hosted",
   "specs":{"context_window":0,"max_output_tokens":0,
            "modalities":{"input":["audio"],"output":["transcription"]},"supports_reasoning":false},
   "pricing":{"input_usd_per_mtok":7.5,"output_usd_per_mtok":0,
              "cache_read_usd_per_mtok":null,"cache_write_usd_per_mtok":null}}
]}
"""

ASSEMBLYAI = r"""
## Pricing

### Text to Speech

| Model | Price | Volume discounts |
| - | - | - |
| AssemblyAI-TTS-1 | \$15 per 1M input characters | Available |
| AssemblyAI-TTS-1.1 | \$15 per 1M input characters | Available |

### Pre-recorded Speech to Text

| Model | Price per Hour | Volume discounts |
| - | - | - |
| AssemblyAI-STT-3.7 | \$0.21/hr | Available |
| Universal-2 | \$0.15/hr | Available |

### Streaming Speech to Text

| Model | Price per Hour (session duration) | Volume discounts |
| - | - | - |
| AssemblyAI-STT-3.7-Realtime-Agent | \$0.45/hr | Available |
| AssemblyAI-STT-3.7-Realtime | \$0.30/hr | Available |
| Universal-3.6 Pro Realtime | \$0.45/hr | Available |

### Dictation

| Model | Price per Hour | Volume discounts |
| - | - | - |
| Dictation API | \$0.62/hr | Available |
"""


def subq_page(until: str | None = "2027-01-04T01:00:00Z") -> str:
    promo = f'data-promo-end="{until}"'

    def row(label: str, base: str, sale: str = "") -> str:
        if not sale:
            cell = "Free"
        elif until:
            cell = (
                f'<span data-promo="true" {promo}><s><span>Was </span>${base}</s>'
                f"<span>, now </span>${sale}</span>"
                f'<span data-promo-post="true" {promo} hidden="">${base}</span>'
            )
        else:
            cell = "$" + base
        return f"<dt>{label} tokens</dt><dd>{cell}</dd>"

    offer = f'<p data-promo="true" {promo}><b>50% off</b></p>' if until else ""
    return f"""
    <p>Prices in USD, before tax.</p>
    <section><h2 id="pr-list-title">Pay as you go</h2>{offer}
    <h3><b>SubQ</b> <!-- -->Savant</h3><span>Per 1M tokens</span><dl>
    {row("Input", "0.10", "0.05")}
    {row("Output", "0.50", "0.25")}
    {row("Cached input", "0.01", "0.005")}
    </dl>
    <h3><b>SubQ</b> Snap</h3><span>Per 1M tokens</span><dl>
    {row("Text input", "0.04", "0.02")}
    {row("Image input", "0.08", "0.04")}
    {row("Output", "0")}
    </dl></section>
    <section><h2>Subscriptions</h2><dt>Input tokens</dt><dd>Free</dd></section>
    """


NEURALWATT = """{
  "object":"list","scope":"public","data":[
  {"id":"qwen-3.8-27b-flex","object":"model","owned_by":"neuralwatt","max_model_len":262128,
   "architecture":{"input_modalities":["text","image"],"output_modalities":["text"]},
   "metadata":{"display_name":"Qwen 3.8 27B Flex","priority_tier":"flex","deprecated":false,
     "limits":{"max_context_length":262128,"max_output_tokens":131072},
     "pricing":{"service_tier":"flex","currency":"USD","pricing_tbd":false,
        "input_per_million":0.2925,"output_per_million":2.08,"cached_input_per_million":0.1625,
        "cached_output_per_million":null,"flex_discount_multiplier":0.65}}},
  {"id":"deepseek-v4.1-flash-speed","object":"model","owned_by":"neuralwatt","max_model_len":1048560,
   "architecture":{"input_modalities":["text"],"output_modalities":["text"]},
   "metadata":{"display_name":"DeepSeek V4.1 Flash Speed","priority_tier":"speed","deprecated":false,
     "limits":{"max_context_length":1048560,"max_output_tokens":393216},
     "pricing":{"service_tier":"standard","currency":"USD","pricing_tbd":false,
        "input_per_million":0.15,"output_per_million":0.60,"cached_input_per_million":null,
        "cached_output_per_million":null,"flex_discount_multiplier":null}}},
  {"id":"bison-1","object":"model","owned_by":"neuralwatt","max_model_len":65521,
   "architecture":{"input_modalities":["text","image"],"output_modalities":["decisions"]},
   "metadata":{"display_name":"Bison 1","priority_tier":"standard","deprecated":false,
     "limits":{"max_context_length":65521,"max_output_tokens":0},
     "pricing":{"service_tier":"standard","currency":"USD","pricing_tbd":false,
        "input_per_million":0.18,"output_per_million":0,"cached_input_per_million":0.018,
        "cached_output_per_million":null,"flex_discount_multiplier":null}}}
]}
"""

ASSEMBLYAI_GATEWAY = """{"data":[{
  "id":"claude-haiku-5-5","name":"Haiku 5.5","retirement_date":0,
  "context_length":1000000,"top_provider":{"context_length":1000000,"max_completion_tokens":128000},
  "supported_parameters":["max_tokens","reasoning_effort","image_input","stream","tools"],
  "available_regions":["us","eu","global"],"default_provider":{"id":"bedrock","name":"AWS Bedrock"},
  "pricing":{
    "us":{"prompt":0.11,"completions":0.55,"input_cache_read":0.011,"input_cache_write":0.1375,"input_cache_write_1h":0.22},
    "eu":{"prompt":0.11,"completions":0.55,"input_cache_read":0.011,"input_cache_write":0.1375,"input_cache_write_1h":0.22},
    "global":{"prompt":0.1,"completions":0.5,"input_cache_read":0.01,"input_cache_write":0.125,"input_cache_write_1h":0.2},
    "regional_increase_percent":0.1
  },
  "providers":[{"id":"bedrock","name":"AWS Bedrock","prices":[
    {"tier":"default","endpoints":["chat_completions"],"geo":"us",
     "input":[{"prompt_size":"0-100K","price":0.11},{"prompt_size":"100K+","price":0.55}],
     "output":[{"prompt_size":"0-100K","price":0.55},{"prompt_size":"100K+","price":2.75}],
     "cached_input":0.011,"cache_write":[{"ttl":"5m","price":0.1375},{"ttl":"1h","price":0.22}]},
    {"tier":"default","endpoints":["chat_completions"],"geo":"eu",
     "input":[{"prompt_size":"0-100K","price":0.11},{"prompt_size":"100K+","price":0.55}],
     "output":[{"prompt_size":"0-100K","price":0.55},{"prompt_size":"100K+","price":2.75}],
     "cached_input":0.011,"cache_write":[{"ttl":"5m","price":0.1375},{"ttl":"1h","price":0.22}]},
    {"tier":"default","endpoints":["chat_completions"],"geo":"global",
     "input":[{"prompt_size":"0-100K","price":0.1},{"prompt_size":"100K+","price":0.5}],
     "output":[{"prompt_size":"0-100K","price":0.5},{"prompt_size":"100K+","price":2.5}],
     "cached_input":0.01,"cache_write":[{"ttl":"5m","price":0.125},{"ttl":"1h","price":0.2}]}
  ]}]
}]}"""
