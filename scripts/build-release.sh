#!/usr/bin/env bash
# Build locally from the published tag, independent of the current checkout.
set -euo pipefail
if [[ $# != 1 || ! $1 =~ ^v?[0-9][A-Za-z0-9_.-]{0,126}$ ]]; then
  echo "Usage: bash scripts/build-release.sh <version-tag>" >&2
  exit 2
fi

tag=$1
repo=abhi1693/ai-model-catalog
published=$(gh release view "$tag" --repo "$repo" --json tagName,isDraft,isPrerelease,publishedAt \
  --jq 'select(.isDraft == false and .isPrerelease == false and .publishedAt != null) | .tagName')
if [[ $published != "$tag" ]]; then
  echo "Expected a published release for $tag" >&2
  exit 1
fi

url="https://github.com/$repo.git"
# Annotated tags have a separate object ID. Build the commit they point to.
refs=$(git ls-remote --exit-code "$url" "refs/tags/$tag" "refs/tags/$tag^{}")
revision=$(awk 'NR == 1 || /\^\{\}$/ {oid = $1} END {print oid}' <<<"$refs")
[[ $revision =~ ^[0-9a-f]{40}$ ]] || exit 1
context="$url#$revision"
args=(--target production --label "org.opencontainers.image.revision=$revision" --label "org.opencontainers.image.version=$tag")

# Verify the changelog before building either app image.
docker build "${args[@]}" --file docs/Dockerfile --build-arg "CATALOG_RELEASE=$tag" \
  --build-arg CATALOG_API --build-arg CATALOG_SITE_URL --build-arg CATALOG_DOCS_URL --build-arg DOCS_GTM_ID \
  --tag "ai-model-catalog-docs:$tag" "$context"
docker build "${args[@]}" --tag "ai-model-catalog-api:$tag" "$context:backend"
docker build "${args[@]}" --tag "ai-model-catalog-web:$tag" "$context:frontend"
