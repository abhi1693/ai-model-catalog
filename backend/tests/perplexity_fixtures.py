"""Synthetic excerpts with the pricing structures used in Perplexity's Markdown."""

WRITE = r"""> | Model | Input (\$/1M) | Output (\$/1M) | Cache read (\$/1M) | Cache write (\$/1M) | Service tiers | Docs |
> | - | - | - | - | - | - | - |"""

READ = r"""> | Model | Input (\$/1M) | Output (\$/1M) | Cache read (\$/1M) | Service tiers | Docs |
> | - | - | - | - | - | - |"""

AGENT = rf"""
# Agent API Models
Source: https://docs.perplexity.ai/docs/agent-api/models

## Available Models

Where a table has no **Cache write** column or shows an em dash, written tokens bill at the input rate.

> [tab] Anthropic
>
> `anthropic/claude-opus-4-5` and `anthropic/claude-sonnet-4-5` are deprecated. They sunset on January 22, 2027, and are not available from that date.
>
{WRITE}
> | `anthropic/claude-opus-4-5` | 5.00 | 25.00 | 0.50 | 6.25 | — | — |
> | `anthropic/claude-sonnet-4-5` | 3.00 | 15.00 | 0.30 | 3.75 | — | — |

> [tab] OpenAI
>
{WRITE}
> | `openai/gpt-6.3-astra` | 8.00 (≤272k) 16.00 (>272k) | 40.00 (≤272k) 60.00 (>272k) | 95% off input | 10.00 (≤272k) 20.00 (>272k) | `fast`, `flex`, `priority` Flex requests return HTTP 400. | — |
> | `openai/gpt-5.4-nano` | 0.20 | 1.25 | 90% off input | — | `fast`, `flex`, `priority` Fast and Priority requests use default processing and rates. | — |

> [tab] Google
>
{READ}
> | `google/gemini-4-argon` | 4.00 | 20.00 | 0.20 | `flex` | — |
> | `google/gemini-3.8-flash` | 0.75 | 3.75 | 0.075 | `flex` | — |
> | `google/gemini-3.7-flash` | 0.75 | 3.75 | 0.075 | `flex` | — |

> The `google/gemini-3.8-flash` and `google/gemini-3.7-flash` rates apply through December 31, 2026. Reasoning tokens are billed at the output-token rate.

> [tab] xAI
>
{WRITE}
> | `xai/grok-4.6` | 2.00 (\<200k) 4.00 (≥200k) | 6.00 (\<200k) 12.00 (≥200k) | 0.50 (\<200k) 1.00 (≥200k) | — | — | — |

> [tab] Perplexity
>
{READ}
> | `perplexity/sonar` | 0.25 | 2.50 | 0.0625 | — | — |

## Service tiers

Use the listed token prices for `default`, multiply them by 0.5 for `flex`, or multiply them by 2 for `priority`. The API accepts `fast` as an alias for `priority`.

# Pricing
Source: https://docs.perplexity.ai/docs/getting-started/pricing

## Agent API Pricing

### Tool Pricing

| Tool | Price | Description |
| - | - | - |
| **`web_search` (standard)** | \$0.0025 per invocation | Web |
| **`web_search` (Fast Search)** | \$0.001 per invocation | Fast |

## Embeddings API Pricing

### Contextualized Embeddings v2

| Model | Dimensions | Price (\$/1M tokens) | Images (\$/1M tokens) |
| - | - | - | - |
| `pplx-embed-v2-context-0.6b` | 1024 | \$0.02 | \$0.40 |

### Standard Embeddings

| Model | Dimensions | Price (\$/1M tokens) |
| - | - | - |
| `pplx-embed-v1-0.6b` | 1024 | \$0.004 |

### Contextualized Embeddings

| Model | Dimensions | Price (\$/1M tokens) |
| - | - | - |
| `pplx-embed-context-v1-4b` | 2560 | \$0.05 |

## Decisions API Pricing

| Model | Price (\$/1M input tokens) | Output tokens | Per-request fee |
| - | - | - | - |
| `pplx-decider-v1.3` | \$0.02 | Free | None |
| `guardian-1-decider` | \$0.02 | Free | None |

> **Batch:** Decisions requests in the Batch API bill input tokens at the same prices.

### Web grounding

Each search costs \$0.001 (\$1 per 1,000).
Each successful URL fetch costs \$0.0005.

# Unrelated API
Source: https://docs.perplexity.ai/docs/other

{READ}
> | `not/a-real-id` | 1 | 2 | 3 | — | — |
"""

ORCH_HEADER = r"""> | Model | Usage tier | Context window | Max output | Input (\$/1M) | Output (\$/1M) | Cache read (\$/1M) |
> | - | - | - | - | - | - | - |"""

MEDIA = r"""
`openai/gpt-image-2` is deprecated. It sunsets on February 10, 2027, and is not available from that date. If you call this model, change to `openai/gpt-image-2.6-sunburst` or `openai/gpt-image-2.6-flare` before that date.

| Model | Usage tier | Input (\$/1M) | Output (\$/1M) | Cache read (\$/1M) |
| - | - | - | - | - |
| [`openai/gpt-image-2`](https://docs.perplexity.ai/docs/orchestrator/image-generation) | Tier 0 | 5.00 | 30.00 | 1.25 |

| Model | Usage tier | Input (\$/1M) | Output (\$/1M) | Reasoning (\$/1M) | Cache read (\$/1M) |
| - | - | - | - | - | - |
| [`google/nano-banana-3`](https://docs.perplexity.ai/docs/orchestrator/image-generation) | Tier 0 | 1.50 | 30.00 | 7.50 | 0.15 |

| Model | Output | Price |
| - | - | - |
| [`bytedance/seedream-5`](https://docs.perplexity.ai/docs/orchestrator/image-generation) | Image, `2k` | \$0.09 per image |

## Video Models

| Model | Output | Price |
| - | - | - |
| [`bytedance/seedance-2-6`](https://docs.perplexity.ai/docs/orchestrator/video-generation) | Video, 720p | \$0.2528 per second |
| [`bytedance/seedance-2-6`](https://docs.perplexity.ai/docs/orchestrator/video-generation) | Video, 1080p | \$0.622 per second |

## Access by Usage Tier
"""

ORCHESTRATOR = rf"""
## Available Models

> [tab] Anthropic
>
> `anthropic/claude-opus-4-5` and `anthropic/claude-sonnet-4-5` are deprecated. They sunset on January 22, 2027, and are not available from that date.
>
{ORCH_HEADER}
> | `anthropic/claude-haiku-5-5` | Tier 1 | 1,000,000 | 128,000 | 0.10 (≤100k) 0.50 (>100k) | 0.50 (≤100k) 2.50 (>100k) | 0.01 (≤100k) 0.05 (>100k) |
> | `anthropic/claude-opus-4-5` | Tier 0 | 200,000 | 64,000 | 5.00 | 25.00 | 0.50 |
> | `anthropic/claude-sonnet-4-5` | Tier 0 | 200,000 | 64,000 | 3.00 | 15.00 | 0.30 |

> [tab] OpenAI
>
{ORCH_HEADER}
> | `openai/gpt-6.3-astra` | Tier 1 | 1,000,000 | 128,000 | 8.00 (≤272k) 16.00 (>272k) | 40.00 (≤272k) 60.00 (>272k) | 0.40 (≤272k) 0.80 (>272k) |
> | `openai/gpt-6-luna` | Tier 1 | 1,050,000 | 128,000 | 0.10 (≤272k) 0.20 (>272k) | 0.50 (≤272k) 0.75 (>272k) | 0.01 (≤272k) 0.02 (>272k) |
> | `openai/gpt-5.4-nano` | Tier 1 | 400,000 | 128,000 | 0.20 | 1.25 | 0.02 |

> [tab] Google
>
{ORCH_HEADER}
> | `google/gemini-4-argon` | Tier 1 | 1,048,576 | 64,000 | 4.00 | 20.00 | 0.20 |
> | `google/gemini-3.8-flash` | Tier 1 | 1,048,576 | 64,000 | 0.75 | 3.75 | 0.075 |

> The `google/gemini-3.8-flash` rates apply through December 31, 2026.

> [tab] DeepSeek
>
{ORCH_HEADER}
> | `perplexity/deepseek-v4.1-flash` | Tier 0 | 262,144 | 65,536 | 0.30 | 1.20 | 0.006 |
> | `perplexity/deepseek-v4.1-flash-1214` | Tier 0 | 1,048,576 | 393,216 | 0.30 | 1.20 | 0.006 |

> DeepSeek V4.1 Flash 1017 is deprecated. It sunsets on January 15, 2027. If you call `perplexity/deepseek-v4.1-flash`, change to `perplexity/deepseek-v4.1-flash-1214` before then.

> [tab] Amazon
>
{ORCH_HEADER}
> | `amazon/ergo-1.0` | Tier 0 | 1,000,000 | 131,072 | 1.00 | 3.00 | 0.03 |

## Image Models
{MEDIA}

## Billing

* **Cache writes** with the default lifetime are billed once, at 1.25 times the input rate, on Anthropic models and on `openai/gpt-6.3-astra` and the `openai/gpt-6-*` models. The default lifetime is five minutes on Anthropic models. One-hour cache writes, available on Anthropic models, are billed at 2 times the input rate. On `amazon/ergo-1.0`, cache writes are billed at 1.25 times the input rate.
* **Reasoning tokens** are billed at the output rate otherwise.

### Service Tiers

OpenAI models accept `service_tier: "fast"` as an alias for `priority`.

| OpenAI model | Response `service_tier` for `fast` or `priority` | Token rates |
| - | - | - |
| GPT-6 models: `openai/gpt-6.3-astra` and `openai/gpt-6-*` | `fast` | 2× the listed rates |
| GPT-5.4 Nano: `openai/gpt-5.4-nano` | `default` | Listed rates |
| All other OpenAI models | `priority` | 2× the listed rates |

`flex` costs 0.5× the listed token rates on supported OpenAI models. Four OpenAI models reject `flex` with HTTP 400:

* `openai/gpt-6.3-astra`, `openai/gpt-6.2-sol`, and `openai/gpt-6.2-astra`: unavailable.
* `openai/gpt-5.3-codex`: unavailable.

Google Gemini models accept `flex`, which costs 0.5× the listed token rates.

## Other Models
"""
