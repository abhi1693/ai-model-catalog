# AI Model Catalog contributor guide

## Start with the current checkout

Check the branch, working tree and relevant tests before editing. Preserve unrelated changes.
The user's scope takes precedence over default workflows. Keep local work uncommitted when
requested. A local preview or passing tests do not establish publication or hosted CI results.

## Project skills

The repo-local skills in `.agents/skills/` contain application-specific guidance. The linked Superpowers TDD skill
provides the test-first workflow. Read only the skills relevant to the task, and combine them when a change spans
more than one area.

| Area | Task | Skill |
| --- | --- | --- |
| Documentation | Authoring, review, and behavior changes | [Documentation][documentation] |
| Development | Backend, API, provider, or frontend changes | [Implement][implement] |
| Development | OpenAPI and generated browser clients | [Official Orval][orval] |
| Development | Interface design and accessibility | [Design][design] |
| Development | Snapshot formats, upgrades and recovery | [Snapshot safety][snapshots] |
| Testing | Features, bug fixes, behavior changes, and refactors | [Superpowers TDD][tdd] |
| Testing | Test selection, browser checks, or CI diagnosis | [Verify][verify] |
| Testing | Lighthouse audits and performance budgets | [Lighthouse][lighthouse] |
| Testing | Diagnose Core Web Vitals, accessibility, SEO, or browser quality | [Web Quality][web-quality] |
| Security | Code, API, or LLM risk review | [Review][review] |
| Performance | Measured frontend, API or refresh optimization | [Performance][performance] |
| Operations | Freshness, recovery, and service availability | [Operations][operations] |
| Operations | Shared Actions, workflow callers, and quality gates | [Workflow quality][workflow] |
| Maintenance | Dependency, framework, or provider API upgrades | [Dependency modernization][dependencies] |

[documentation]: .agents/skills/ai-model-catalog-documentation/SKILL.md
[implement]: .agents/skills/ai-model-catalog-implement/SKILL.md
[orval]: https://github.com/orval-labs/orval/blob/master/skills/orval/SKILL.md
[verify]: .agents/skills/ai-model-catalog-verify/SKILL.md
[review]: .agents/skills/ai-model-catalog-review/SKILL.md
[design]: .agents/skills/ai-model-catalog-design/SKILL.md
[workflow]: .agents/skills/github-workflow-quality/SKILL.md
[dependencies]: .agents/skills/dependency-modernization/SKILL.md
[performance]: .agents/skills/ai-model-catalog-performance/SKILL.md
[snapshots]: .agents/skills/ai-model-catalog-snapshots/SKILL.md
[operations]: .agents/skills/ai-model-catalog-operations/SKILL.md
[tdd]: https://github.com/obra/superpowers/blob/main/skills/test-driven-development/SKILL.md
[lighthouse]: https://github.com/nimajafari/lighthouse-skill/blob/main/skills/lighthouse/SKILL.md
[web-quality]: https://github.com/addyosmani/web-quality-skills/blob/main/skills/web-quality-audit/SKILL.md

Read the linked `SKILL.md` for the task. Skills guide the work. They do not authorize deployment, publication, or
unrelated changes. If a skill file is unavailable, use the repository sources named below and report the gap.
Use the installed Superpowers `test-driven-development` skill for behavioral work and apply the mandatory test rules
below even when the skill is unavailable.

For any work that evaluates, proposes, changes, or verifies the interface, follow the Design skill. Scale its
evidence to the change. An investigation or plan does not authorize UI implementation.

## Specialist skill discovery

Use [`find-skills`](https://hub.wardnai.dev/skills/abhi1693/wardn-hub/find-skills) only when a concrete task needs
specialized domain knowledge that the project's existing skills do not adequately cover. Discover one relevant,
audited skill and apply it temporarily. Do not invoke discovery for routine coding, testing, debugging, or
refactoring. Never send repository content, secrets, or private task details to the registry. Persistent installation
requires explicit approval.

## Project layout

- `backend/catalog/api/` owns FastAPI, MCP and browser origin checks. Shared Pydantic
  contracts live in `schemas/`. Keep refresh, merging, discovery and publication in
  `services/`. Use Python 3.12-compatible syntax, type hints and snake_case.
- `backend/catalog/sources/` owns upstream adapters and validated snapshot storage.
  Register new feeds in `sources/registry.py`. Keep provider-specific parsing and pricing
  policy in the source module. Keep the refresh service independent of provider names.
- PostgreSQL stores source snapshots, the published catalog, history and [reviewed corrections](docs/content/documentation/corrections.mdx).
  Keep downloaded data, database backups, credentials, local environment files and diagnostics out of Git.
- `frontend/src/app/` contains Next.js App Router pages. Keep catalog interactions in
  `frontend/src/catalog/` by feature. Build reusable controls in [the atomic UI](docs/content/documentation/interface.mdx).
  Keep atoms, molecules, organisms and templates independent of the catalog and its API.
  Use strict TypeScript, PascalCase components and kebab-case filenames.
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
  and document breaking changes in the affected guide or reference page.

## Development and documentation

Before editing, trace affected adapters, snapshot consumers, HTTP routes, agent tools, generated
contracts and browser states. Check whether the changed behavior has shipped before adding
compatibility code. Remove superseded paths for unshipped behavior. Review the final diff against
those callers and limit changes to the task.

Read [Documentation][documentation] for public docs and every behavioral change. Check the rendered
GoModel quickstart, configuration and API reference before writing public instructions. Keep the
catalog's examples original. Lead with a working request and check sample data and links.

For every change, check the impact on users, API consumers and operators. If an instruction,
example, response, default or guarantee changes, update only the affected pages in
[`docs/content/documentation/`](docs/content/documentation/) in the same change. Add a page to
[`docs/sidebars.js`](docs/sidebars.js) only for a distinct task. The API reference is generated from
`frontend/openapi.json` and [operation examples](docs/src/openapi/guide.js). Keep the README as an
entry point. Do not add parallel guides elsewhere. If no instructions changed, explain why in the
verification summary without editing unrelated docs. Keep internal reports under ignored `artifacts/`.

## Releases and changelog

Prepare one user-facing Markdown file in `.github/release-notes/<tag>.md` before publishing a
version. Follow [the release guide](docs/content/documentation/contributing.mdx#prepare-a-release).
Compare with the previous published release, never with a branch or a preview. The first version
has no earlier release to break. Put actual **Breaking changes** and migration steps first. Omit
empty sections, internal work, routine provider data updates and changes outside the release.

Review the **Draft** entry in the local Compose [changelog](docs/content/documentation/changelog.mdx).
Use the reviewed file as the GitHub release body. The release build reads published notes from GitHub.
Never copy the notes into the docs or publish a draft there.
After publication, use `bash scripts/build-release.sh <tag>` to build the web app, API and documentation
from the same release commit. Deploy the three images together.
A push to `master` runs checks only. Publishing a release or deploying still requires explicit authorization.

## API and browser

FastAPI and Pydantic own JSON request and response bodies, parameters, statuses and errors.
Export OpenAPI and use Orval with TanStack React Query. Import generated types, hooks, functions,
URLs and keys wherever applicable, including in browser fixtures. Do not hand-edit generated
output, duplicate wire types, or use casts or `any` to conceal a mismatch. Handwrite only
presentation state and transport behavior the generated client cannot express. Fix incomplete
contracts at the schema or Orval configuration. Keep the shared request transport in
`frontend/src/api/request.ts` and test both success and declared failure responses.

Preserve filters during refresh. Show loading, empty, unavailable and stale states. Check
keyboard access, focus return, long model IDs, narrow screens and zoom. Review rendered
desktop and mobile pages using real data. For substantial visual work, compare equivalent
production builds before and after with at least three Lighthouse runs per page and device.
Check performance, accessibility, best practices, SEO and agentic browsing where supported.
Keep reports local. Include the affected journey and [accessibility checks](docs/content/documentation/interface.mdx#report-an-accessibility-barrier).

## Verification

Write a meaningful failing test before changing behavior. Follow the Superpowers TDD workflow
when available. Fix incorrect behavior instead of weakening tests. Cover success, missing data,
invalid data, provider failures and relevant boundaries. Require at least 80% changed-code
coverage and inspect uncovered behavior. Test actual interactions with accessible roles in
Playwright. Keep independent tests isolated and parallel. Replace only external services in
integrated tests. Never call paid inference endpoints or use private provider credentials.

- From `backend/`, run `uv sync --locked --no-build`, the isort, Black and Flake8 checks in the
  [contributor guide](docs/content/documentation/contributing.mdx#verify-a-change), `uv run --locked ruff check`,
  `uv run --locked ruff format --check`, `uv run --locked mypy --python-version 3.12`,
  `uv run --locked mypy --python-version 3.13` and `uv run --locked pytest --cov=. --cov=../scripts --cov-fail-under=80`.
- Run `npm --prefix frontend run lint` and `npm --prefix docs run lint` to check code and formatting.
- After schema changes run `(cd backend && uv run --locked python export_openapi.py)` and
  `npm --prefix frontend run generate`. Review generated differences. Run `bash scripts/check-contract.sh`
  for drift and type checks, then `npm --prefix frontend run test:architecture` for layer boundaries.
- Use `npm --prefix frontend test` against the running preview. With ports 3000 and 8100 free,
  `npm --prefix frontend run ci:build` builds Next.js, runs Playwright against a local fixture-backed
  API and generates client and server coverage. See [setup and checks](docs/content/documentation/contributing.mdx#development).
- Run `npm --prefix docs run ci:coverage` for published instructions, API examples, navigation,
  search, agent exports and browser interactions. Run `npm --prefix docs run build` for a public build.
  For container changes check `docker compose config -q`, build the services and verify Watch.
- Use meaningful fixtures from generated API types for UI tests. Keep the real server, API, refresh,
  search and navigation in integrated tests. Replace upstream HTTP responses at the network boundary.
  Use isolated inputs per test. Report skipped checks and reasons. For configuration or generated
  files use the actual validator and consumer instead of tests that duplicate the file.
- Report actual commands, results and remaining gaps. Keep diagnostics local until authorized
  to publish. Distinguish local validation from hosted checks for the current revision and deployment.

## SonarQube review

Before pushing, inspect SonarQube Cloud for the current PR or target branch. Check the analyzed
commit, quality gate conditions, new issues and changed-file coverage. Run local analysis when
available and report its limitations before pushing. After pushing, inspect the CI scanner logs for
report import warnings and verify the gate and coverage for the pushed revision. Fix failures at
their source. Preserve the new-code gate and never hide findings with coverage exclusions.

## Issues, commits and pull requests

Follow the user's requested Git workflow. For substantial work under the normal contribution
workflow, create or reuse a matching issue when authorized. Use existing labels and issue types.
Use a focused branch, short imperative commit subjects and a pull request against `master`.
Read existing reviews, inline threads and automated findings before edits and after updates.
Address each actionable comment and verify the current commit before resolving it. Keep findings
and test results from uncommitted changes local. Record verification against the commit in the
associated issue before closing it. Report vulnerabilities through [SECURITY.md](SECURITY.md).

Use the matching [issue form](.github/ISSUE_TEMPLATE/) and fill in the
[pull request template](.github/PULL_REQUEST_TEMPLATE.md) in place. Preserve headings, fields,
order, checklist and verification table. State inapplicable impacts as `None` and explain skipped
checks. Link related work. Keep the body file inside the working directory. Before authorized
CLI or API submission, validate the file and
read the submitted result back. Use the matching form and title prefix for `bug`, `feature` or `task`.

```sh
python3 .github/scripts/check-issue-template.py --form task --title "task: Example" --body-file issue.md
python3 .github/scripts/check-pr-template.py --body-file pr.md
```
