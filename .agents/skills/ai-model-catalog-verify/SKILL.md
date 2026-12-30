---
name: ai-model-catalog-verify
description: Select and run AI Model Catalog checks for backend behavior, generated contracts, responsive browser journeys or CI failures.
---

# Verify the catalog change

Define the observable result first. For a fix, reproduce the failure with a meaningful test.
Use [the development setup](../../../docs/content/documentation/contributing.mdx#development) and run the narrowest affected checks
before the wider suite. Record commands, failures, environment and revision.

| Area | Focused checks |
| --- | --- |
| Source adapter, refresh and fallback | `backend/tests/test_sources.py`, `test_collectors.py` and `test_notices.py` |
| Rates, metadata, search and publication | `test_rich.py`, `test_discovery.py`, `test_api.py` and `test_gateway_example.py` |
| Schema or tool change | `npm --prefix frontend run ci:generate`, inspect the diff, then `bash scripts/check-contract.sh` |
| UI dependencies | `npm --prefix frontend run test:architecture` and `npm --prefix frontend run typecheck` |
| Browser journey | `npm --prefix frontend test -- tests/catalog.spec.ts` against a running preview, or the related spec |
| Submission checks | `backend/tests/test_issue_template_checker.py` and `test_pr_template_checker.py` |
| Guides, reference, navigation and published examples | `npm --prefix docs run ci:coverage` with ports 4283 and 8114 available, followed by `npm --prefix docs run build` for public URLs |

## Reproduce CI

From `backend/`, run locked uv commands for Ruff lint and formatting, strict mypy on 3.12 and
3.13 and pytest with `--cov=. --cov-fail-under=80`. Inspect uncovered behavior.
Use isolated temporary storage and fixtures from public upstream response formats.

With ports 3000 and 8100 free, run `npm --prefix frontend run ci:build`. It builds the app,
runs Chromium against Next.js and FastAPI with only upstream sources replaced, then validates
LCOV paths and executed lines. Avoid interrupting an existing Watch session. Check accessible
roles, keyboard navigation, loading, empty, error and stale states. Test LAN access separately
against a running preview. Cover agent tools and direct HTTP paths when their contracts change.

For UI changes use the [design](../ai-model-catalog-design/SKILL.md) and
[performance](../ai-model-catalog-performance/SKILL.md) checks. For hosted failures inspect
the job log and matching commit. Distinguish local results, CI outcomes and actual deployment.
