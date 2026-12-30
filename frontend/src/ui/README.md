# Shared UI

The [App Router](../app/) supplies the pages. The [catalog](../catalog/) owns model data, filter
state, React Query and provider rules. This directory holds the reusable parts of those pages.
Choose a layer by what a component combines.

| Layer | Responsibility | Examples |
| --- | --- | --- |
| [Atoms](atoms/) | One visual primitive or control | `Button`, `Badge`, `Skeleton` |
| [Molecules](molecules/) | Controls for one task | `Picker`, `CopyField`, `Pagination`, `SearchField` |
| [Organisms](organisms/) | A complete section or interaction | `ResultsTable`, `Dialog`, `PageHeader` |
| [Templates](templates/) | A page layout with content slots | `PageLayout` |

Each layer can import components from its own layer and simpler layers. Keep shared UI free
of app routes, generated DTOs, API clients and catalog decisions. Put one shared component in each
kebab-case file. Keep feature components with their domain, even if more than one page uses them.

For example, [ModelTable](../catalog/browse/model-table.tsx) supplies columns, rows and sort actions
to [ResultsTable](organisms/results-table.tsx). The shared table renders the accessible headings.
The feature decides how to show a missing rate, a service tier or an unavailable capability.

## Composing a page

- Pass navigation, branding and actions from [CatalogLayout](../catalog/layout.tsx).
- Use `Button` for a command and a link for navigation. Supply a label for `IconButton`.
  `Button` defaults to `type="button"`. Opt into form submission explicitly.
- Give `Picker` labeled options. Use its search option for long provider lists and its multiple
  mode for capabilities. Pass provider artwork from the feature via `renderIcon`.
- Give `CopyField` a value and the name of what it copies. Keep the icon visible without hover.
  Test keyboard feedback and the fallback on a LAN preview.
- Mount `Dialog` while open. Give it a unique title ID, place the heading first in the focus
  order and keep the opening control mounted so focus returns on dismissal.
- Reserve space for data with a `Skeleton` in the affected component. During background checks,
  keep usable results and selected filters visible. Expose loading and error states to assistive
  technology. Respect reduced motion.

[tokens.css](tokens.css) defines colors, focus and control dimensions. [base.css](base.css)
owns the page shell and [controls.css](controls.css) owns shared controls. Keep the responsive
rules for a model, price or provider beside its feature. [globals.css](../app/globals.css)
sets the import order.

Run `npm --prefix frontend run test:architecture` at the repository root. It checks import
boundaries and that the pages use all four layers. Check real interactions in
[Playwright](../../tests/) and review the [accessibility guidance](../../../ACCESSIBILITY.md).
