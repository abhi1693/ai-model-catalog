---
name: dependency-modernization
description: Review dependency, framework, and provider API upgrades against locked versions and actual application use.
---

# Modernize a dependency without widening the change

Use for Dependabot PRs, security updates, framework upgrades, or provider API migrations. Inspect the installed and
locked versions in `backend/uv.lock`, `frontend/package-lock.json`, or Docker and Actions pins. Read upstream release notes and
migration guidance for the exact version span. Search this repository for affected APIs and identify behavior and
generated contracts that must remain compatible before editing.

Make the smallest compatible change and remove superseded code made obsolete by that upgrade. Preserve unrelated
dependency versions. For Python, use uv and keep the lockfile consistent with `backend/pyproject.toml`. The
[official uv skill](https://github.com/astral-sh/agent-plugins/blob/main/plugins/astral/skills/uv/SKILL.md) is a
reference for tool behavior. For FastAPI, prefer installed-version docs and relevant
[official skill](https://github.com/fastapi/fastapi/blob/master/fastapi/.agents/skills/fastapi/SKILL.md) guidance.
For Next.js, read `frontend/node_modules/next/dist/docs/` for the installed version before a generic skill or
codemod. Check server rendering, direct browser calls to FastAPI and Markdown discovery separately.

For an upstream change, check exact model IDs, rates, units, error behavior and availability with representative
fixtures. Keep generated datasets out of Git. For OpenAI changes, use the installed `openai-docs` skill to check
current API behavior. Use the provider's own release notes for other upstream APIs. For schema changes, regenerate
`frontend/openapi.json`, tool descriptions and Orval through `npm --prefix frontend run ci:generate`.
Verify the lockfiles, types, affected integration tests and actual runtime. Report deferred upgrades and remaining
risks alongside the adopted changes.

The [dependency-upgrade skill](https://github.com/wshobson/agents)
is a reference for complex migrations. Its generic commands and sample dependency versions are not project policy.
