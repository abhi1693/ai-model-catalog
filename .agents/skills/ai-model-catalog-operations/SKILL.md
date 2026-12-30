---
name: ai-model-catalog-operations
description: Investigate AI Model Catalog refresh failures, stale data, service readiness, LAN access and recovery.
---

# Diagnose catalog availability

Identify the environment and the affected offering. Establish whether the failure is a browser,
API, publication or upstream problem before restarting services or modifying configuration.

1. For a local preview, inspect `docker compose ps`, `docker compose config --quiet` and recent
   backend logs. Check the [preview settings](../../../docs/content/documentation/self-hosting.mdx).
   Redact secrets and private addresses from shared evidence.
2. Compare `/v1/model` for the exact provider and ID with `/v1/catalog.json`, the provider view
   and `/v1/index.json`. Inspect source age, stale flags, response status and ETag. HTTP success
   alone cannot establish freshness. Account for the 30-minute refresh loop and initial collection.
3. Trace the failing adapter and its stored snapshot. Distinguish missing public rates, a stale
   snapshot, an expired correction, a failure before publication and a confirmed retirement.
   Preserve the last valid data. Reproduce with a temporary copy and controlled HTTP failures.
4. For LAN problems compare the browser origin with the actual FastAPI origin, including ports.
   Confirm the app or docs site and the API are reachable. Verify the CORS decision. Check public
   origins, generated links and trusted development hosts. Avoid permissive origin rules.
5. After an authorized fix, verify fresh data and the original consumer path. Separate local
   checks, hosted CI and evidence from a live deployment. State any remaining uncertainty.
