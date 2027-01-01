<p align="center">
  <img src="frontend/src/app/icon.svg" width="88" alt="Wardn AI">
</p>

<h1 align="center">AI Model Catalog</h1>

<p align="center">
  <strong>An open-source pricing engine and change feed for AI models.</strong><br>
  Find compatible models, compare workload costs and plan migrations.
</p>

<p align="center">
  <a href="https://models.wardnai.dev/">Catalog</a> ·
  <a href="https://docs.wardnai.dev/models/">Documentation</a> ·
  <a href="https://docs.wardnai.dev/models/api-reference/">API Reference</a> ·
  <a href="https://models-api.wardnai.dev/openapi.json">OpenAPI</a>
</p>

<p align="center">
  <a href="https://github.com/abhi1693/ai-model-catalog/actions/workflows/ci.yml"><img src="https://github.com/abhi1693/ai-model-catalog/actions/workflows/ci.yml/badge.svg?branch=master" alt="CI"></a>
  <a href="https://sonarcloud.io/dashboard?id=abhi1693_ai-model-catalog"><img src="https://sonarcloud.io/api/project_badges/measure?project=abhi1693_ai-model-catalog&amp;metric=alert_status" alt="SonarQube quality gate"></a>
  <a href="https://sonarcloud.io/component_measures?id=abhi1693_ai-model-catalog&amp;metric=coverage"><img src="https://sonarcloud.io/api/project_badges/measure?project=abhi1693_ai-model-catalog&amp;metric=coverage" alt="Test coverage"></a>
</p>

The catalog combines [direct provider data](https://docs.wardnai.dev/models/sources/#which-sources-are-checked)
with Models.dev, LiteLLM, genai-prices, Portkey and llm-prices. The snapshot below covers
**12,536 listings across 334 providers**, including **2,388 with conditional pricing**.

[![The catalog showing model filters, token prices, context windows and capabilities on Cerebras and OpenAI](.github/assets/models.png)](https://models.wardnai.dev/)

## Features

- [Search models](https://docs.wardnai.dev/models/find-and-compare/#narrow-the-results) by capability, context, format, protocol or status.
- [Browse provider profiles](https://docs.wardnai.dev/models/find-and-compare/#browse-a-provider) for API settings and pricing coverage.
- [Compare up to five listings](https://docs.wardnai.dev/models/find-and-compare/#compare-listings) side by side using the same workload.
- [Check model specs](https://docs.wardnai.dev/models/specifications/) for limits, SDKs, licenses, weights and benchmarks.
- [Get itemized cost estimates](https://docs.wardnai.dev/models/prices/#estimate-a-text-request) without sending a prompt or running inference.
- [Compare pricing rules](https://docs.wardnai.dev/models/prices/#choose-the-right-rate) for long prompts, caching, batch jobs and priority tiers.
- [Price media and tools](https://docs.wardnai.dev/models/prices/#media-and-tool-charges) by image, second, song, page or search.
- [Choose a route and execution time](https://docs.wardnai.dev/models/prices/#routes-and-execution-times) to check regional and scheduled prices.
- [Check pricing coverage](https://docs.wardnai.dev/models/prices/#read-a-price-table-in-json) for missing charges and expiring rates.
- [Compare price sources](https://docs.wardnai.dev/models/prices/#check-sources-and-changes) and see which input, output or cache rates disagree.
- [Review price history](https://docs.wardnai.dev/models/prices/#price-history) by charge and route, including percentage changes.
- [Follow changes](docs/content/documentation/changes.mdx) by model, provider or change type via RSS or JSON.
- [Track retirements](https://docs.wardnai.dev/models/deprecations/) and compare suggested replacements.
- [Try the JSON API](https://docs.wardnai.dev/models/api-reference/) with interactive requests and an OpenAPI schema.
- [Sync a gateway](https://docs.wardnai.dev/models/gateway/) with a full snapshot or changed provider files.
- [Connect agents via MCP or WebMCP](https://docs.wardnai.dev/models/agents/) with six read-only tools.
- [Download Markdown](https://docs.wardnai.dev/models/agents/#read-markdown) for individual models, guides or the full catalog.
- [Check source freshness](https://docs.wardnai.dev/models/freshness/) and see when a saved snapshot is in use.
- [Apply price corrections](https://docs.wardnai.dev/models/corrections/) to an exact listing with a review deadline.
- [Self-host with Docker Compose](https://docs.wardnai.dev/models/self-hosting/) and keep snapshots and history across restarts.
- [Monitor sync failures](https://docs.wardnai.dev/models/self-hosting/#monitor-the-api) with Prometheus metrics or OpenTelemetry exports.

## Try a lookup

```sh
curl -fsS 'https://models-api.wardnai.dev/v1/model?provider=cerebras&upstream_id=inkling-2-small'
```

Read `models[0].prices` for USD per million text tokens. Match `price_source`
to a URL in `sources` to check when the rate was verified. No provider key is required.

The hosted API, MCP server and WebMCP tools are free for personal use. For
commercial use, [contact WardnAI](mailto:desk.abhimanyu@gmail.com) for a
paid agreement before connecting. The [hosted terms](https://models.wardnai.dev/legal/terms)
leave the [MIT license](LICENSE) for self-hosted code unchanged.

[Quick Start](https://docs.wardnai.dev/models/) ·
[Data sources](https://docs.wardnai.dev/models/sources/) ·
[Contributing](https://docs.wardnai.dev/models/contributing/) ·
[Accessibility](https://docs.wardnai.dev/models/interface/) ·
[Code of conduct](CODE_OF_CONDUCT.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
