---
name: ai-model-catalog-design
description: Audit, propose, implement or verify AI Model Catalog interface changes, including responsive behavior, accessibility and interaction copy.
---

# Design a catalog interaction

Read [the shared UI guide](../../../docs/content/documentation/interface.mdx) and
[accessibility guidance](../../../docs/content/documentation/interface.mdx#report-an-accessibility-barrier). Confirm the served revision and data source.
Keep analysis and proposals read-only unless implementation is requested.

## Establish the task

Follow a real journey from the initial viewport to its outcome and back. Use the problem report
or screenshot to select the affected states. Inspect the current page on a phone and desktop.
Record the exact route, viewport, provider, model ID and data used. Label synthetic fixtures in
review notes. Check empty, slow, stale, partial and failed responses when they affect the decision.

For a proposal, compare approaches against the same task and include trade-offs, reading order
and measurable acceptance criteria. For a change, record a baseline and verify the same states
afterwards. A single control fix needs only the relevant consumers and interactions.

## Apply the shared system

- Compose the [atomic layers](../../../docs/content/documentation/interface.mdx). Reuse tokens, interaction
  patterns and accessible names. Keep display logic for units, provider IDs and retirement
  notices in the catalog. Hide unsupported options without losing evidence in the API.
- Use the shared, styled controls in both the catalog and documentation, including Try it.
  Avoid browser-native dropdowns, date and time pickers, numeric spinners and validation bubbles.
  Use `Picker` for fixed values and `DateTimeField` for UTC. Preserve semantic HTML, form
  constraints and keyboard access. Check open controls inside dialogs in light and dark themes.
- Keep the name, provider and price basis easy to scan. Label modalities, units and thresholds.
  Check zero and missing rates, a long namespaced model ID and multiple replacements.
- Keep copy controls discoverable on touch. Verify keyboard navigation, focus return, Escape,
  feedback and separate upstream and canonical IDs. Exercise the searchable provider picker,
  combined filters, pagination, replacement links and comparison on narrow screens.
- Retain meaningful server output during revalidation. Reserve space per component for loading.
  Preserve table semantics and visible focus. Keep horizontal overflow within the relevant region.

## Verify the rendered result

Check the first viewport and full page on desktop and mobile, zoom, reduced motion and keyboard
navigation. Review screenshots and scroll dimensions for clipping and layout shifts. Check
[a production build](../ai-model-catalog-performance/SKILL.md) and the focused Playwright journey.
Keep captures and any remaining defects under ignored `artifacts/design-reviews/`.
