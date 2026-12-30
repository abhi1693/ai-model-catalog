---
name: ai-model-catalog-review
description: Review AI Model Catalog changes for correctness, data integrity, compatibility, security and missing tests.
---

# Review catalog changes

Establish the base revision, changed paths, requested scope and working tree. For a PR, read
the discussion, review threads, current checks and SonarQube analysis. Separate new findings
from pre-existing ones. Start with concrete defects and give each a location, failing scenario,
impact and practical verification. State any gaps if no actionable finding remains.

## Trace data to its consumers

- Check exact provider ID, model ID, channel, region, date and tier. Look for floating-point
  conversion, absent fields turned into zero, false flags shown as supported, partial pricing
  tables combined across sources, incorrect units and inferred retirement dates.
- Follow a malformed or unavailable feed through cache fallback, timestamps and publication.
  Check stale responses, expired corrections and partial shard downloads. Verify consumers
  can keep their previous data if validation fails.
- Check public HTTP errors, OpenAPI, generated browser types, agent discovery and example
  consumers together. Verify the read-only interface cannot trigger an upstream refresh.
- Treat provider URLs, labels, Markdown and logos as untrusted input. Review fixed destinations,
  response limits, origin checks, local file paths, HTML escaping and link schemes. Keep
  credentials and internal addresses out of examples, artifacts and logs.
- Check responsive layouts, focus order and error recovery through [Design](../ai-model-catalog-design/SKILL.md).
  Check CI permissions and artifact trust before accepting a new workflow.

Report verified behavior separately from assumptions. Cite test and gate results only for their
actual revision. Use [SECURITY.md](../../../SECURITY.md) for sensitive concerns.
