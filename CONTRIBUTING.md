# Contributing to AI Model Catalog

[Run the catalog](README.md#quick-start) and reproduce the behavior before changing it.
For a price correction, include the provider, exact upstream model ID, billing unit, effective
date and public evidence. See [how the catalog selects rates](API.md#refresh-and-correct-the-feed).

## Propose a change

Search existing issues and pull requests. For a substantial change, open a matching
[issue form](https://github.com/abhi1693/ai-model-catalog/issues/new/choose) to agree on scope.
Keep credentials, downloaded snapshots, local environment files and build artifacts out of Git.
Use the [security policy](SECURITY.md) for sensitive reports and follow the
[code of conduct](CODE_OF_CONDUCT.md).

Work on a branch and open a pull request against `master`. Fill in the
[pull request template](.github/PULL_REQUEST_TEMPLATE.md) in place. Include a regression test
for changed behavior, report the actual checks and explain skipped checks. Use `None` for impacts
that do not apply. Resolve review threads and bring the branch up to date before merging.

For a CLI or API submission, keep the body file inside the working directory. Use the matching
`bug`, `feature` or `task` title prefix and preserve the issue form labels. Validate the body
before posting and check the submitted result.

```sh
python3 .github/scripts/check-issue-template.py --form bug --title "bug: Example" --body-file issue.md
python3 .github/scripts/check-pr-template.py --body-file pr.md
```

## Development

Local checks use Python 3.12 or newer, uv, Node.js 24 and npm. Install the dependencies
and Chromium from the repository root.

```sh
(cd backend && uv sync --locked --no-build)
npm --prefix frontend ci --ignore-scripts
(cd frontend && npm exec --no -- playwright install chromium)
```

### Add a source

Choose an adapter according to what the upstream publishes.

| Upstream data | Adapter | Example |
| --- | --- | --- |
| Prices and capabilities for one provider | `ProviderFeed` returns validated offerings. Use `json_models` for decimal-safe JSON or parse the response bytes directly. | [Cerebras](backend/catalog/sources/cerebras.py) |
| Retirements and replacements | `NoticeFeed` maps exact upstream IDs to notices. A separate document URL can point to a machine-readable copy. | [OpenAI](backend/catalog/sources/notices/openai.py) |
| A directory spanning multiple providers | A directory loader returns a catalog with source timestamps, offerings and optional metadata. | [Models.dev](backend/catalog/sources/models_dev/source.py) |

1. Add the adapter under [sources](backend/catalog/sources/). Give each feed a unique
   name and a fixed public HTTPS URL. Keep provider-specific units and rules in the adapter.
2. Register it in [the source registry](backend/catalog/sources/registry.py). A provider
   can supply both a direct feed and a notice feed. Set `allow_directory_prices=False`
   when a missing direct rate could mean variable pricing.
3. Use [fixture responses](backend/tests/test_sources.py) to check valid, malformed and
   unavailable data. Verify a failed refresh preserves the last valid rates and timestamp.

Shared [schemas](backend/catalog/schemas/) describe the public data.
[Services](backend/catalog/services/) merge and publish snapshots. The
[API](backend/catalog/api/) serves them to browsers and agents.

### Verify the changes

FastAPI and Pydantic own the HTTP schema. After a contract change, regenerate OpenAPI,
the browser tool definitions and the Orval React Query client.

```sh
(cd backend && uv run --locked python export_openapi.py)
npm --prefix frontend run generate
bash scripts/check-contract.sh
```

Check the backend, [shared UI layers](frontend/src/ui/README.md) and production build.

```sh
docker compose config -q
(
  cd backend
  uv run --locked ruff check
  uv run --locked ruff format --check
  uv run --locked mypy --python-version 3.12
  uv run --locked mypy --python-version 3.13
  uv run --locked pytest --cov=. --cov-fail-under=80
)
npm --prefix frontend run test:architecture
npm --prefix frontend run build
```

Choose the browser run that fits your environment.

- **Running preview** — With Compose running, use `npm --prefix frontend test` to check
  the current public listings. Set `BASE_URL` for another preview. The tests use the same
  host on port 8100 unless `TEST_API_ORIGIN` specifies another API origin.
- **CI** — With ports 3000 and 8100 free, use `npm --prefix frontend run ci:build`.
  This builds Next.js, starts both services, exercises them in Chromium and writes coverage
  to `frontend/reports/`. The API reads fixed upstream responses, so a provider outage
  cannot change the test data.

[CI](.github/workflows/ci.yml) checks generated files, runs both test suites, builds the
Compose services and scans dependencies and code. Trusted runs send Python, browser and
Next.js server coverage to [SonarQube Cloud](https://sonarcloud.io/dashboard?id=abhi1693_ai-model-catalog)
and wait for the quality gate.

Provider icons come from
the [Models.dev artwork](frontend/public/models-dev-license.txt) and [Lobe Icons](https://github.com/lobehub/lobe-icons). The UI
tints monochrome artwork locally. To refresh the SVGs, pass a reviewed Models.dev source
archive to [the icon sync script](scripts/sync-provider-icons.py).
