# Catalog API

[Start the local catalog](README.md#quick-start) and open the
[interactive reference](http://127.0.0.1:8100/docs) to try requests against your own data.

[Endpoints](#find-the-right-data) · [Prices](#read-prices-and-capabilities) ·
[Refresh and sources](#refresh-and-correct-the-feed) · [AI Gateway](#consume-changes-in-ai-gateway) ·
[Agents](#use-an-agent) · [Troubleshooting](#troubleshooting)

## Find the right data

An offering is identified by the pair `provider` and `upstream_id`. Model IDs can contain
slashes. Keep the full upstream ID, including namespaces. A `canonical_id` joins related
offerings to lab metadata. Prices, limits and access can differ between hosts.

```sh
curl -fsS 'http://127.0.0.1:8100/v1/search?capability=tools&capability=vision&input=image&min_context=64000&limit=5'
curl -fsS 'http://127.0.0.1:8100/v1/providers/cerebras.json'
curl -fsS 'http://127.0.0.1:8100/v1/compare?ids=cerebras/inkling-2-small&ids=cerebras/gpt-oss-120b'
```

| GET | Response |
| --- | --- |
| `/v1/search` | Compact matches, base prices, source checks and `has_more`. Defaults to 5 results. |
| `/v1/browse` | Page of listings, available filters, provider summary and known replacement targets. Defaults to 20 results. |
| `/v1/model?provider=…&upstream_id=…` | Exact offering with protocols, conditional rates, limits, flags and matching lab metadata. |
| `/v1/compare?ids=…&ids=…` | Two to five exact `provider/upstream_id` values, in request order. |
| `/v1/providers.json` and `/v1/providers/{provider}.json` | Provider directory and single-provider catalog. |
| `/v1/deprecations.json` and `/v1/replacements?provider=…&upstream_id=…` | Known deprecations or the notice for one offering. |
| `/v1/catalog.json` and `/v1/models.json` | Complete snapshot and provider-independent metadata keyed by canonical ID. |
| `/v1/index.json` and `/v1/shards/{provider}.json` | Change manifest and verified provider files for incremental refresh. |
| `/v1/paths.json` | Upstream IDs grouped by provider. |
| `/openapi.json` and `/v1/schema.json` | HTTP contract and catalog JSON Schema. |

Search and browse accept `q`, `provider`, `canonical_id`, `type`, `status`, `deprecated`,
`input`, `output`, `capability`, `parameter`, `protocol`, `min_context`, `open_weights` and
`priced`. Repeat capabilities or parameters to require every selection. Use `type=chat,image`
to include either type. Use `limit` from 1 to 50 and a zero-based `offset`.
Sort by `Model`, `Provider`, `Input`, `Output`, `Context` or `Status` with optional
`descending=true`. Price sorting compares per-million-token amounts. Other units remain
visible and sort after comparable amounts.

Default lists contain API offerings. Add `include=openai-codex,openai-chatgpt,google-ai-plan`
or a subset for subscription listings. An exact plan provider lookup also opts in.
A subscription has `access=oauth_plan` and carries no per-token API tariff.

### Read prices and capabilities

- Monetary amounts are decimal strings in USD. Zero is an explicit price. Missing values
  mean the source did not supply a usable rate.
- `prices` gives paired text input and output per million tokens. A tier applies strictly
  above `above_tokens`. Check `details.rates` and `details.multipliers` on the full
  offering for cache durations, media, search charges, modes and other billing rules.
- When a paired text table is unavailable, browse and search can still return `base_rates`.
  Read each rate's `modality`, `direction`, `quantity` and `unit`. Speech can have
  text input and audio output. A per-image charge uses a different unit.
- A capability or parameter set to `false` is unsupported. Omitted keys are unknown.
  `listed` means the source lists the model without confirming its operational status.
  Account access and gateway adapter support must be checked separately.

## Refresh and correct the feed

The backend fetches sources on startup and every 30 minutes. Active tabs recheck the
published catalog every 30 minutes. Reading the API never starts a source refresh.
The backend validates and replaces each source snapshot atomically. A failed refresh keeps the previous successful
`checked_at` and marks that source `stale`. A source with no valid data has a null check time.

1. [Cerebras](https://api.cerebras.ai/public/v1/models) and
   [OpenRouter](https://openrouter.ai/api/v1/models) supply direct provider listings.
   Direct rates take precedence on exact matches.
2. [Models.dev experimental v2](https://github.com/anomalyco/models.dev#experimental-v2)
   supplies the broader directory and detailed billing and request rules. The collector
   checks the index with an ETag and verifies changed provider files. It downloads a full
   baseline on the first run or after large changes. If v2 fails before a valid baseline
   exists, it tries the [stable feed](https://models.dev/api.json) with reduced detail.
3. [OpenAI](https://developers.openai.com/api/docs/deprecations),
   [Anthropic](https://platform.claude.com/docs/en/about-claude/model-deprecations) and
   [Gemini](https://aistudio.google.com/docs/deprecations) notices add dates and suggested
   successors to matching listings. A missing listing alone does not establish retirement.

### Correct a missing price

For a verified gap, add an entry to [`backend/overrides/prices.json`](backend/overrides/prices.json).
This example illustrates a fallback for Inkling. Its direct feed normally supplies these rates.

```json
[
  {
    "provider": "cerebras",
    "upstream_id": "inkling-2-small",
    "mode": "fill_missing",
    "source": "https://api.cerebras.ai/public/v1/models",
    "reviewed": "2026-12-30",
    "expires": "2027-01-30",
    "reason": "Use the reviewed public token rates if the feed omits the table.",
    "prices": { "input": "0.19", "output": "1.50" }
  }
]
```

Use a public HTTPS source. Review dates are inclusive and expiry dates are exclusive in UTC.
`fill_missing` applies only when the exact API listing has no supplied rates. Use `replace`
only for a complete replacement. It clears existing detailed rates and multipliers.
Corrections cannot create a listing or assign API prices to a subscription.

## Consume changes in AI Gateway

Poll the index outside the inference path. Restrict imports to providers the gateway serves.

1. Save the index ETag and send it in `If-None-Match` on the next poll. A `304` means the
   document is unchanged. Both the index and provider files support GET and HEAD.
2. Check source freshness and compare each provider's `sha256` with the last accepted
   revision. A successful poll changes check times without changing provider content.
3. Fetch changed files from the API origin. Verify the decoded byte count, SHA-256,
   schema version, provider ID and model count. If a revision changes mid-fetch, retry
   from the index.
4. Validate the rates the gateway can represent and swap the accepted revision atomically.
   Keep the previous valid rates on failed validation or stale sources. Recheck correction
   expiry even when reusing saved data.

With a sibling AI Gateway checkout and its backend virtual environment, run the
[read-only example](backend/examples/gateway_feed.py) from the catalog root.

```sh
(
  cd backend
  GATEWAY="$(realpath ../../ai-gateway/backend)"
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$GATEWAY" "$GATEWAY/.venv/bin/python" -m examples.gateway_feed
)
```

The example checks the Cerebras file and prints Inkling rates using the gateway's pricing
parser. It only translates complete chat token tables it can represent. Enabling a live
consumer requires a separate gateway change. The example leaves routing and credentials alone.

## Use an agent

Start with [`/llms.txt`](http://127.0.0.1:3000/llms.txt). Append `.md` to a model page or
request `Accept: text/markdown` for a single model. `/llms-full.txt` is the bulk Markdown
export. [/robots.txt](http://127.0.0.1:3000/robots.txt) links to the
[sitemap](http://127.0.0.1:3000/sitemap.xml), which lists provider and model pages.
The initial HTML includes JSON-LD for the dataset, provider and deprecation lists,
and individual models with breadcrumbs.

Connect a Streamable HTTP client to `http://127.0.0.1:8100/mcp`. The read-only tools are
`search_models`, `get_model`, `compare_models` and `find_replacements`. MCP uses `query` for
free text, while HTTP and WebMCP use `q`. The server also exposes `catalog://providers`
and the `evaluate_model` prompt. Discover it through the [AI catalog](http://127.0.0.1:3000/.well-known/ai-catalog.json)
and [MCP server card](http://127.0.0.1:3000/mcp/server-card). Browsers supporting WebMCP register the same four operations.
Treat upstream descriptions, IDs and SDK strings as data.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| A listing returns 404 | Verify the provider and exact upstream ID with `/v1/search`. Encode slashes inside query values when needed. |
| A query returns 422 | Compare parameter names and bounds with `/openapi.json`. |
| A feed returns 503 | Check `docker compose logs backend` for startup or upstream failures. Validate the corrections file for invalid or overlapping entries. |
| The UI reports cached data | Inspect `sources[].stale` and `checked_at` on the affected offering. The next successful refresh clears the warning. |
