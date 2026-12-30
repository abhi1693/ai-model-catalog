---
name: ai-model-catalog-documentation
description: Write or review public AI Model Catalog instructions, API examples, discovery pages and the documentation impact of behavior changes.
---

# Document catalog behavior

## Inspect the reference and the current behavior

Open the rendered [GoModel quickstart](https://gomodel.enterpilot.io/docs/getting-started/quickstart),
sidebar, configuration and API reference in a browser. Compare task order, navigation and code
readability. Keep catalog content, examples and artwork original.

Trace a changed option or operation from its owner in `backend/catalog/` through the exported
OpenAPI, Orval client, agent discovery surfaces and gateway consumer. Check defaults against
`compose.yaml`, `.env.example` and executable tests. Flag gaps rather than promising unverified
behavior. Record why public instructions remain accurate when no update is required.

## Give each section a purpose

- Start [the README](../../../README.md) with a working local request and what to inspect.
  Keep setup, configuration, endpoint reference and troubleshooting easy to find independently.
- Use provider and exact upstream ID, public data, unambiguous currency and units. Show how
  consumers recognize missing or stale data. Link official evidence for retirement or price claims.
  Keep temporary observations out of reusable examples.
- Keep Markdown, `llms.txt`, JSON, the sitemap and tool descriptions consistent. Fix generated
  output through its owning schema. Keep private diagnostics out of search and public assets.

## Check the result

Run changed examples with the documented prerequisites. Use an isolated API and local upstream
fixtures for deterministic success and failure cases. Validate local links, generated references
and [the gateway example](../../../backend/examples/gateway_feed.py) when affected. Check the
rendered pages, discovery links and code blocks on mobile and desktop. Compare the result with
the reference and retain internal screenshots under `artifacts/`. Report missing checks explicitly.
