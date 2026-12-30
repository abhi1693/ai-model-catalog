---
name: ai-model-catalog-performance
description: Measure and improve AI Model Catalog page performance, API latency, payload size or provider refresh cost.
---

# Measure the affected catalog path

Before changing code, define a user action and repeatable measure. Record revision, dataset,
viewport, build mode, cache state and sample count. Use a frozen fixture or the same snapshot
for both runs. Keep diagnostic files under ignored `artifacts/`.

## Browser

Serve a production Next.js build against an isolated API. Capture the affected list, detail or
provider journey. Run Lighthouse at least three times per page on desktop and mobile under
matching conditions. Retain raw reports and compare medians, LCP and individual CLS values.
Check performance, accessibility, best practices, SEO and agentic browsing where available.
Use a trace to identify the dominant cause. Check initial SSR and background requests separately.
Keep useful content, keyboard access, metadata and component-level loading intact.

## API and refresh

Separate cold collection and parsing from publication, serialization and steady reads. Measure
a compact browse request as well as an index, changed shard and conditional hit where relevant.
Compare bytes, latency and upstream request counts for the same provider set. Use deterministic
HTTP responses to reproduce timeouts or a single changed provider. Confirm ETags, merge policy,
freshness and error behavior still hold. Report observed results and any remaining trade-offs.
