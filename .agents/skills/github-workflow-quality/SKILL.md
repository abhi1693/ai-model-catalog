---
name: github-workflow-quality
description: Change or diagnose AI Model Catalog GitHub Actions using the shared abhi1693/actions contracts and evidence.
---

# Maintain GitHub workflow quality

Use for `.github/workflows/`, release gates, action pins, secrets, permissions, or a CI failure that points to a
workflow. First inspect the caller and the pinned revision of `abhi1693/actions`. Read the actual `workflow_call`
inputs, outputs, secrets, permissions, and validation fixtures at that revision before changing a caller. Use the
existing Python, Node and security workflows where they fit. Use a local job for catalog-specific checks that
the shared contracts cannot express. Keep changes scoped to the owning repository.

## Protect workflow boundaries

Pin every action and reusable workflow by full commit SHA. Keep default permissions read-only and grant OIDC
only to the trusted SonarQube job. Check fork, Dependabot, internal PR, merge group, manual dispatch and master
push behavior. Run untrusted code with no repository secrets. Inspect quoting, artifact paths, working directories
and exit codes. Keep the aggregate check sensitive to failed, cancelled and unexpectedly skipped jobs.

Check the current revision's Python XML, pytest results and both LCOV files before scanning. Verify import
paths in the scanner logs and the actual SonarQube quality gate for that commit. Do not disable a gate or
exclude shipped code to get a passing result. Keep analysis mode changes separate from workflow edits.

## Reproduce failures

Find the head SHA, run attempt and failed step. Reproduce the command with the versions from
[CI](../../../.github/workflows/ci.yml). Run `actionlint` and `zizmor` on workflow edits. Validate the
caller inputs against the pinned reusable workflow and run focused contract or script tests. For changes
to the CI summary, check trusted, untrusted, skipped and failed scenarios. Report any unavailable checks.
After an authorized push, follow the new run through completion. Stop if the user asks.

Use [github-actions-security](https://github.com/konstruktoid/agent-instructions-skills)
for a deeper workflow security review and
[bash-defensive-patterns](https://github.com/wshobson/agents)
for nontrivial shell changes. Apply their relevant checks to this repository's contracts.
Consult the deployment-pipeline-design or github-actions-templates skills from
[wshobson/agents](https://github.com/wshobson/agents) only for a release redesign or an unfamiliar workflow shape.
