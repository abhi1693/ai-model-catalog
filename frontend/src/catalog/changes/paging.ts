import type {
  ChangePage,
  GetModelParams,
  ListChangesParams,
} from "../../api/catalog";
import type { Cursor } from "../page-options";

// The API returns "after" pages oldest first. Display both directions
// newest first and derive the return cursor from the visible boundary.
export function changePages(
  page: ChangePage | undefined,
  { before, after }: Cursor,
) {
  const items = page?.items ?? [];
  const rows = after ? items.slice().reverse() : items;
  const first = rows[0]?.id;
  const last = rows.at(-1)?.id;
  return {
    rows,
    newer: before || (after && page?.has_more) ? { after: first } : undefined,
    older: after || (!after && page?.has_more) ? { before: last } : undefined,
  };
}

export function priceHistoryParams(
  { provider, upstream_id }: GetModelParams,
  position: Cursor,
): ListChangesParams {
  return {
    provider,
    upstream_id,
    kind: "price",
    include_price_sources: true,
    compact: true,
    ...position,
    limit: 5,
  };
}
