<p align="center">
  <img src="frontend/src/app/icon.svg" width="88" alt="Wardn AI">
</p>

<h1 align="center">AI Model Catalog</h1>

<p align="center">
  <strong>Compare AI models across providers.</strong><br>
  Find prices, context limits, supported parameters and retirement dates in one self-hosted catalog.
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

A model can have a different price, context limit or retirement date on each host.
AI Model Catalog brings together provider feeds, [Models.dev](https://models.dev)
and retirement notices so you can check one listing and see where each rate came from.

[![Compare model prices, context windows, capabilities and status on Cerebras and OpenAI](.github/assets/models.png)](https://models.wardnai.dev/)

## Try a lookup

```sh
curl -fsS 'https://models-api.wardnai.dev/v1/model?provider=cerebras&upstream_id=inkling-2-small'
```

Read `models[0].prices` for USD per million tokens and `sources` for the last successful checks.
[Quick Start](https://docs.wardnai.dev/models/) includes Python and TypeScript examples.

## Explore the catalog

- [Find and compare models](https://docs.wardnai.dev/models/find-and-compare/), [interpret rates](https://docs.wardnai.dev/models/prices/) and [plan a replacement](https://docs.wardnai.dev/models/deprecations/).
- Check [which sources win](https://docs.wardnai.dev/models/sources/), [how often data updates](https://docs.wardnai.dev/models/freshness/) and [how to report a missing price](https://docs.wardnai.dev/models/corrections/).
- [Sync a gateway](https://docs.wardnai.dev/models/gateway/), [connect an agent](https://docs.wardnai.dev/models/agents/) or [run the stack with Docker Compose Watch](https://docs.wardnai.dev/models/self-hosting/).

[Contributing](https://docs.wardnai.dev/models/contributing/) ·
[Accessibility](https://docs.wardnai.dev/models/interface/) ·
[Code of conduct](CODE_OF_CONDUCT.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
