<p align="center">
  <img src="frontend/src/app/icon.svg" width="88" alt="Wardn AI">
</p>

<h1 align="center">AI Model Catalog</h1>

<p align="center">
  <strong>Compare AI models across providers.</strong><br>
  Find prices, context limits, supported parameters and retirement dates in one self-hosted catalog.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#providers">Providers</a> ·
  <a href="API.md">API reference</a> ·
  <a href="#agents">Agents</a> ·
  <a href="#ai-gateway">AI Gateway</a>
</p>

<p align="center">
  <a href="https://github.com/abhi1693/ai-model-catalog/actions/workflows/ci.yml"><img src="https://github.com/abhi1693/ai-model-catalog/actions/workflows/ci.yml/badge.svg?branch=master" alt="CI"></a>
  <a href="https://sonarcloud.io/dashboard?id=abhi1693_ai-model-catalog"><img src="https://sonarcloud.io/api/project_badges/measure?project=abhi1693_ai-model-catalog&amp;metric=alert_status" alt="SonarQube quality gate"></a>
  <a href="https://sonarcloud.io/component_measures?id=abhi1693_ai-model-catalog&amp;metric=coverage"><img src="https://sonarcloud.io/api/project_badges/measure?project=abhi1693_ai-model-catalog&amp;metric=coverage" alt="Test coverage"></a>
</p>

The same model can cost different amounts on different hosts. Look it up by provider and model ID
to check how each host bills it, which features it supports and when the data was last verified.
Use the browser, query the JSON API or connect an MCP client.

[![Catalog table comparing model prices, context windows, capabilities and status across Cerebras and OpenAI](.github/assets/models.png)](#quick-start)

## Quick start

You need Git, Docker Compose with Watch support and internet access for the first refresh.
The catalog reads public feeds without provider API keys or paid inference calls.

```sh
git clone --depth 1 https://github.com/abhi1693/ai-model-catalog.git
cd ai-model-catalog
docker compose up --build --watch
```

Open [Models](http://127.0.0.1:3000/) or try a lookup in another terminal once the first refresh finishes.

```sh
curl -fsS 'http://127.0.0.1:8100/v1/model?provider=cerebras&upstream_id=inkling-2-small'
```

Read `models[0].prices` for the input and output rates in USD per million tokens.
Check `sources` for verification times and stale data. A missing rate means the price is unknown.
An explicit zero means the provider lists it as free.

## Features

- **Find a model.** Combine capabilities, modalities, supported parameters and minimum context
  in one search. Select the model name for a quick view or its ID for the full specification.
- **Compare prices.** Select **+** beside two to five listings across searches. Check text, audio,
  image and cache charges in their original units, including context tiers.
- **Plan a migration.** [Deprecations](http://127.0.0.1:3000/deprecations) links to provider
  notices, retirement dates and recommended replacements when available.
- **Keep a local copy.** Download [the full catalog](http://127.0.0.1:8100/v1/catalog.json)
  or [one provider](http://127.0.0.1:8100/v1/providers/cerebras.json). Explore filters and
  response schemas in the [interactive API reference](http://127.0.0.1:8100/docs).

## Providers

Browse [all providers](http://127.0.0.1:3000/providers) or open a profile such as
[Cerebras](http://127.0.0.1:3000/providers/cerebras) to see its models, API details and documentation.

The backend checks upstream sources at startup and every 30 minutes. Direct feeds from Cerebras and
OpenRouter take precedence on exact matches. Models.dev supplies the broader directory. OpenAI,
Anthropic and Gemini notices add retirement details. A failed refresh keeps the last valid snapshot
and marks the affected source stale.

See [sources and price corrections](API.md#refresh-and-correct-the-feed) to fill a verified gap or
[add a new source](CONTRIBUTING.md#add-a-source).

## Agents

Give an agent [llms.txt](http://127.0.0.1:3000/llms.txt) or connect a Streamable HTTP MCP client
to `http://127.0.0.1:8100/mcp`. Ask it to find models, compare prices or look up a replacement.
For a single model, append `.md` to the page URL to read its
[Markdown specification](http://127.0.0.1:3000/models/cerebras/inkling-2-small.md).

[Agent discovery](API.md#use-an-agent) covers WebMCP, the MCP server card, JSON-LD, the sitemap
and bulk Markdown.

## AI Gateway

Try the [read-only example](API.md#consume-changes-in-ai-gateway) to parse Cerebras prices
with [AI Gateway](https://github.com/abhi1693/ai-gateway). It leaves live rates unchanged.
To refresh prices independently of gateway releases, a gateway integration can poll the
[change index](http://127.0.0.1:8100/v1/index.json), fetch changed providers and validate
each revision before replacing local rates.

## Configure a local preview

Compose serves Next.js on port 3000 and FastAPI on port 8100. Both listen on all IPv4 interfaces.
Use this unauthenticated preview on a trusted network. Open `http://<host-ip>:3000` on another
device and allow both ports through the firewall for that device. The browser calls the API on
the same host directly.

The `snapshots` volume keeps validated source files across restarts. Watch syncs source code,
assets and corrections, and rebuilds services when dependencies change. Restart Watch after
editing Compose settings or `.env`. For a public deployment, set `CATALOG_SITE_URL` and
`CATALOG_API` to the public HTTPS origins shown in [`.env.example`](.env.example).

## Project resources

[API reference](API.md) · [Troubleshooting](API.md#troubleshooting) ·
[Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) ·
[Security](SECURITY.md) · [Accessibility](ACCESSIBILITY.md) · [MIT license](LICENSE)
