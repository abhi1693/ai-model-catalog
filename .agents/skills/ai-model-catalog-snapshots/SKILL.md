---
name: ai-model-catalog-snapshots
description: Review persisted source snapshots, cache upgrades, fallback behavior and versioned publication for AI Model Catalog.
---

# Change snapshot storage safely

Identify the stored snapshot, its Pydantic reader, producer and all dependent public views.
The development stack persists source snapshots in PostgreSQL in the Compose `postgres_data` volume.
Use an isolated test database and deterministic HTTP responses. Keep real snapshots and credentials out of Git.

## Failure and recovery

1. Check `backend/catalog/sources/cache.py` and the directory loader under `sources/models_dev/`.
   Validate the complete replacement before an atomic swap. Keep the last good record available
   if fetching, decoding, validation or writing fails.
2. Exercise first boot without a snapshot, a warm cache, unchanged and changed shards, an invalid
   upstream response, and an invalid database payload. Check the reported source timestamp and stale flag.
   A failed attempt cannot advance the verification time.
3. Check the versioned schema, served index, shard hashes and conditional GET and HEAD requests.
   Verify a client can keep its last valid dataset if a refresh is incomplete.
4. Establish whether a stored format is deployed before adding a migration. If it is, test the
   reader against existing data in an isolated copy. Describe recovery, rollout order and any
   irreversible steps before a real change. Preserve the original volume.

Use [the refresh guide](../../../docs/content/documentation/corrections.mdx) for reviewed corrections.
Test exact provider and model matching, effective dates, expiry, precedence and the difference between
filling a missing table and replacing an existing one.
