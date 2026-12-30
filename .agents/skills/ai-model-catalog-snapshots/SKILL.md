---
name: ai-model-catalog-snapshots
description: Review persisted source snapshots, cache upgrades, fallback behavior and versioned publication for AI Model Catalog.
---

# Change snapshot storage safely

Identify the stored JSON, its Pydantic reader, producer and all dependent public views.
The development stack persists source files in the Compose `snapshots` volume. Use a temporary
directory and deterministic HTTP responses for tests. Keep real snapshots and credentials out of Git.

## Failure and recovery

1. Check `backend/catalog/sources/cache.py` and the directory loader under `sources/models_dev/`.
   Validate the complete replacement before an atomic swap. Keep the last good record available
   if fetching, decoding, validation or writing fails.
2. Exercise first boot without a snapshot, a warm cache, unchanged and changed shards, an invalid
   upstream response, and a corrupt local file. Check the reported source timestamp and stale flag.
   A failed attempt cannot advance the verification time.
3. Check the versioned schema and served index, shard hashes, conditional GET and the gateway
   example together. Verify an unchanged client keeps its last valid dataset if a refresh is incomplete.
4. Establish whether a stored format is deployed before adding a migration. If it is, test the
   reader against existing data in an isolated copy. Describe recovery, rollout order and any
   irreversible steps before a real change. Preserve the original volume.

Use [the refresh guide](../../../docs/content/documentation/corrections.mdx) for reviewed corrections.
Test exact provider and model matching, effective dates, expiry, precedence and the difference between
filling a missing table and replacing an existing one.
