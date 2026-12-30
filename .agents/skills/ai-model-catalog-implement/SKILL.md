---
name: ai-model-catalog-implement
description: Change an AI Model Catalog adapter, service, FastAPI contract, agent tool or Next.js feature.
---

# Implement a catalog change

Start at the consumer. Reproduce the requested behavior with one provider and exact upstream ID.
Trace its value through the registry, snapshot, merge, exported schema and surface that shows it.
Write the first failing test at the layer that owns the decision.

## Providers and publication

- Choose a provider, notice or directory feed using the [adapter guide](../../../docs/content/documentation/contributing.mdx#add-a-source).
  Register the feed in `backend/catalog/sources/registry.py`. Keep URLs fixed and public. Parse numbers
  with decimal precision and validate the upstream unit before converting. Retain request, duration,
  image and token units separately. Attach evidence for deprecations and replacements.
- Keep provider parsing out of `services/refresh.py`. Validate snapshots before replacement.
  Check [snapshot safety](../ai-model-catalog-snapshots/SKILL.md) if persistence changes.
- Put merge policy in `services/merge.py`. Exercise a missing rate, a real zero, a stale source and
  a conflicting directory record. Match the provider's channel and service tier exactly.
- Trace changes in `services/publication.py` through the index, shard, catalog and
  `backend/examples/gateway_feed.py`. Confirm a consumer can refresh independently of a gateway release.

## HTTP, agents and UI

Use Pydantic in `backend/catalog/schemas/` and declare query fields, response models and errors
in `backend/catalog/api/`. Check HTTP discovery, MCP, browser tools, JSON and Markdown together.
Regenerate OpenAPI, Orval and tool schemas with `npm --prefix frontend run ci:generate`.
Use the generated operations, query keys and types. The browser talks directly to FastAPI.

Read [the UI guide](../../../docs/content/documentation/interface.mdx) and the installed Next.js docs before
changing rendering. Keep status, rate and provider semantics in the feature. Follow the
[design](../ai-model-catalog-design/SKILL.md) and [verification](../ai-model-catalog-verify/SKILL.md)
guides. Check whether the user-facing examples need updating.
