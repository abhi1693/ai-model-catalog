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
