# AI Model Catalog contributor guide

## Start with the current checkout

Check the branch, working tree and relevant tests before editing. Preserve unrelated changes.
The user's scope takes precedence over default workflows. Keep local work uncommitted when
requested. A local preview or passing tests do not establish publication or hosted CI results.

## Project layout

- `backend/catalog/api/` owns FastAPI, MCP and browser origin checks. Shared Pydantic
  contracts live in `schemas/`. Keep refresh, merging, discovery and publication in
  `services/`. Use Python 3.12-compatible syntax, type hints and snake_case.
- `backend/catalog/sources/` owns upstream adapters and validated snapshot storage.
  Register new feeds in `sources/registry.py`. Keep provider-specific parsing and pricing
  policy in the source module. Keep the refresh service independent of provider names.
- `backend/overrides/` contains reviewed corrections. Keep downloaded data, snapshots, credentials,
  local environment files and diagnostics out of Git.
- `frontend/src/app/` contains Next.js App Router pages. Keep catalog interactions in
  `frontend/src/catalog/`. Use strict TypeScript, PascalCase components and kebab-case filenames.
  The browser calls FastAPI directly. Keep backend routes out of Next.js rewrites.
  Read the relevant installed Next.js docs under `frontend/node_modules/next/dist/docs/` before
  changing routing or rendering.
- `compose.yaml` is the local development stack. Use `docker compose up --build --watch`.
  Restart Watch after editing Compose configuration or environment variables.

## Catalog correctness

- Identify a listing by provider and exact upstream model ID. Distinguish separate channels,
  regions and service tiers when present. Never infer a match from a display name.
- Public data describes a provider offering. It does not grant access, install an adapter,
  alter credentials or establish support in a particular gateway.
- Preserve the distinction between missing and zero prices, and between unknown and unsupported
  features. Keep currency, quantity, modality, tier and effective dates explicit. Use Decimal for
  amounts. Select complete compatible rate tables. Never mix rates between providers.
- Attribute sources and preserve verification times on failure. Validate each new snapshot
  before replacing the previous valid one. Disappearance alone does not prove retirement.
- Use fixed public HTTPS sources. Verify official examples and redistribution rights. Corrections
  require evidence and a review deadline. Avoid network access in deterministic collector tests.
- Keep the versioned JSON API compatible with consumers. Trace the impact on downstream clients
  and document breaking changes. Keep examples and startup instructions current in README.md.

## API and browser

FastAPI and Pydantic own JSON request and response bodies, parameters, statuses and errors.
Export OpenAPI and use Orval with TanStack React Query. Import generated types, hooks, functions,
URLs and keys wherever applicable, including in browser fixtures. Do not hand-edit generated
output, duplicate wire types, or use casts or `any` to conceal a mismatch. Handwrite only
presentation state and transport behavior the generated client cannot express.

Preserve filters during refresh. Show loading, empty, unavailable and stale states. Check
keyboard access, focus return, long model IDs, narrow screens and zoom. Review rendered
desktop and mobile pages using real data. For substantial visual work, compare equivalent
production builds with Lighthouse and retain local reports under ignored `artifacts/`.

## Verification

Write a meaningful failing test before changing behavior. Follow the Superpowers TDD workflow
when available. Fix incorrect behavior instead of weakening tests. Cover success, missing data,
invalid data, provider failures and relevant boundaries. Aim for at least 80% changed-code
coverage and inspect uncovered behavior. Test actual interactions with accessible roles in
Playwright. Keep independent tests isolated and parallel. Replace only external services in
integrated tests. Never call paid inference endpoints or use private provider credentials.

- Backend checks run from `backend/` with `uv run --locked pytest --cov=catalog`,
  `uv run --locked ruff check`, `uv run --locked ruff format --check` and `uv run --locked mypy`.
- After schema changes run `(cd backend && uv run --locked python export_openapi.py)` and
  `npm --prefix frontend run generate`. Check the generated diff and test success and error paths.
- Run `npm --prefix frontend run typecheck`, `npm --prefix frontend run build` and
  `npm --prefix frontend test`. Check `docker compose config -q` and verify watch behavior for
  container changes.
- Report actual commands, results and remaining gaps. Keep diagnostics local until authorized
  to publish. When submitting work, use the repository's templates if present, link the issue,
  explain impact, and distinguish local validation from current-revision hosted checks.
