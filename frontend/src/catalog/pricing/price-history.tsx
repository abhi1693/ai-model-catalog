import { useExpanded } from "../use-page-options";
import { type MouseEvent, useRef } from "react";
import { ChevronDown, ChevronLeft, ChevronRight, Rss } from "lucide-react";
import {
  type Change,
  type ChangeDetail,
  type ChangePage,
  type ChangeValue,
  getGetChangesRssUrl,
  type GetModelParams,
  useListChanges,
} from "../../api/catalog";
import { displayDetails } from "../changes/display-details";
import { SourceChange } from "../source-origin";
import { changePages, priceHistoryParams } from "../changes/paging";
import type { Cursor } from "../page-options";
import { Button } from "../../ui/atoms/button";
import { CatalogRetry } from "../catalog-retry";
import { timestamp } from "../changes/activity";

const preview = 6;
const dollars = /^\$(\d+)(?:\.(\d+))?$/;

function Difference({ before, after }: ChangeValue) {
  if (before == null) return "Added";
  if (after == null) return "Removed";
  const previous = dollars.exec(before);
  const next = dollars.exec(after);
  if (!previous || !next) return "—";

  // Compare at the original precision. Only the percentage is rounded.
  const scale = Math.max(previous[2]?.length ?? 0, next[2]?.length ?? 0);
  const amount = ([, whole, fraction = ""]: RegExpExecArray) =>
    BigInt(whole + fraction.padEnd(scale, "0"));
  const from = amount(previous);
  const delta = amount(next) - from;
  if (!delta) return "—";
  if (!from) return "From $0";
  const down = delta < 0n;
  const tenths = ((down ? -delta : delta) * 1000n + from / 2n) / from;
  if (!tenths) return down ? "Down <0.1%" : "Up <0.1%";
  const percent =
    (tenths / 10n).toString() + (tenths % 10n ? "." + (tenths % 10n) : "");
  return (
    <span className={down ? "rate-drop" : "rate-rise"}>
      {down ? "−" : "+"}
      {percent}%
    </span>
  );
}

function Rates({
  unit,
  rows,
  route,
}: {
  unit: string;
  rows: ChangeValue[];
  route?: ChangeDetail;
}) {
  if (
    route?.after === "Added" ||
    route?.after === "Removed" ||
    route?.after === "Rates unchanged"
  ) {
    return (
      <div className="route-values">
        <span>USD {unit}</span>
        {rows.map((row) => (
          <span key={row.label}>
            {row.label} <strong>{row.after ?? row.before}</strong>
          </span>
        ))}
      </div>
    );
  }
  const name = (route ? route.label : "Price changes") + " in USD " + unit;
  const precise = rows.some(
    (row) => (row.before ?? "").length > 9 || (row.after ?? "").length > 9,
  );
  return (
    <table aria-label={name} className={precise ? "precise-rates" : undefined}>
      <thead>
        <tr>
          <th scope="col">USD {unit}</th>
          <th scope="col">Previous</th>
          <th scope="col">New</th>
          <th scope="col">Change</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.label}>
            <th scope="row">{row.label}</th>
            <td data-label="Previous">{row.before ?? "Unpriced"}</td>
            <td data-label="New">{row.after ?? "Unpriced"}</td>
            <td>
              <Difference {...row} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Details({ rows }: { rows: ChangeValue[] }) {
  return (
    <dl className="history-details">
      {rows.map((row, i) => (
        <div key={i}>
          <dt>{row.label}</dt>
          <dd>
            {row.before_origin || row.after_origin ? (
              <SourceChange row={row} />
            ) : (
              <>
                {row.before != null && <span>{row.before} → </span>}
                <strong>{row.after ?? "Not listed"}</strong>
                {row.unit && " " + row.unit}
              </>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Groups({
  changes,
  route,
}: {
  changes: ChangeValue[];
  route?: ChangeDetail;
}) {
  const groups = Map.groupBy(changes, (d) => d.unit ?? "");
  return Array.from(groups, ([unit, rows]) =>
    unit ? (
      <Rates key={unit} unit={unit} rows={rows} route={route} />
    ) : (
      <Details key={unit} rows={rows} />
    ),
  );
}

function Update({ item, grouped }: { item: Change; grouped: boolean }) {
  const [all, toggle] = useExpanded("rates", item.id);
  const details = displayDetails(item.details);
  const prices = details.filter((d) => d.kind === "price");
  const other = details.filter((d) => d.kind !== "price");
  const visible = all ? prices : prices.slice(0, preview);
  const more = prices.length - preview;
  return (
    <div className="history-update">
      <Groups changes={visible.filter((row) => !row.route_changes)} />
      {visible.map(
        (row) =>
          row.route_changes && (
            <div
              key={row.label}
              className="route-update"
              role="group"
              aria-label={row.label}
            >
              <div className="route-title">
                <strong>{row.label}</strong>
                {!grouped && row.after !== "Updated" && (
                  <span data-action={row.after}>{row.after}</span>
                )}
              </div>
              {!grouped && <Groups changes={row.route_changes} route={row} />}
            </div>
          ),
      )}
      {more > 0 && (
        <Button aria-expanded={all} onClick={toggle}>
          {all
            ? "Show fewer rates"
            : "Show " + more + " more rate" + (more === 1 ? "" : "s")}
          <ChevronDown size={14} aria-hidden />
        </Button>
      )}
      {other.length > 0 && <Details rows={other} />}
    </div>
  );
}

// Keep every timestamp and source change. Consecutive route switches can
// share a rate summary only when all labels, units and amounts match.
function historyGroups(rows: Change[]) {
  const groups: {
    items: Change[];
    rates?: ChangeValue[];
    signature?: string;
  }[] = [];
  for (const item of rows) {
    const prices = item.details.filter(
      (d) => d.kind === "price" || d.kind === "schedule",
    );
    const single =
      prices.length === 1 && prices[0].after === "Rates unchanged"
        ? prices[0].route_changes
        : undefined;
    const rates = single?.length ? single : undefined;
    const signature = rates && JSON.stringify(rates);
    const last = groups.at(-1);
    if (signature && last?.signature === signature) last.items.push(item);
    else groups.push({ items: [item], rates, signature });
  }
  return groups;
}

function Entries({
  items,
  rates,
  latest,
}: {
  items: Change[];
  rates?: ChangeValue[];
  latest?: string | null;
}) {
  const grouped = items.length > 1;
  const entries = items.map((item) => (
    <div key={item.id} className="history-entry">
      <div className="history-date">
        {timestamp(item.observed_at, "split")}
        {item.observed_at === latest && item.kinds.includes("price") && (
          <span>Latest</span>
        )}
        {item.kinds.includes("evidence") &&
          !item.kinds.includes("price") &&
          !item.kinds.includes("schedule") && <span>Rates unchanged</span>}
      </div>
      <Update item={item} grouped={grouped} />
    </div>
  ));
  if (!grouped || !rates) return entries;
  return (
    <div
      className="route-series"
      role="group"
      aria-label={items.length + " route updates with unchanged rates"}
    >
      <div className="series-summary">
        <strong>Rates unchanged</strong>
        <Groups
          changes={rates}
          route={items[0].details.find((d) => d.kind === "price")}
        />
      </div>
      {entries}
    </div>
  );
}

function Observations({
  page,
  latestRow,
}: {
  page: ChangePage;
  latestRow?: string;
}) {
  if (!page.first_observed_at)
    return <span>No verified observations yet.</span>;
  const latest = page.last_price_change;
  return (
    <div className="history-summary">
      <span>First observed {timestamp(page.first_observed_at)}</span>
      {latest && latest !== latestRow && (
        <span>Latest change {timestamp(latest)}</span>
      )}
    </div>
  );
}

export function PriceHistory({
  filters,
  api,
  cursor,
  navigate,
}: {
  cursor: Cursor;
  navigate: (cursor: Cursor) => void;
  filters: GetModelParams;
  api: string;
}) {
  const panel = useRef<HTMLElement>(null);
  const { data, isError, error, refetch } = useListChanges(
    priceHistoryParams(filters, cursor),
    { query: { retry: false } },
  );
  const { rows, newer, older } = changePages(data, cursor);
  function paginate(event: MouseEvent, next: Cursor) {
    event.preventDefault();
    navigate(next);
    panel.current?.focus();
  }
  return (
    <section
      className="price-history"
      aria-label="Price history"
      ref={panel}
      tabIndex={-1}
    >
      <div className="history-heading">
        {data && <Observations page={data} latestRow={rows[0]?.observed_at} />}
        {!data && !isError && <span role="status">Loading history…</span>}
        {isError && (
          <CatalogRetry error={error} inline retry={() => void refetch()}>
            Could not load price history.
          </CatalogRetry>
        )}
        <a
          href={api + getGetChangesRssUrl(filters)}
          type="application/rss+xml"
          aria-label="Model RSS feed"
        >
          <Rss size={14} aria-hidden />
          <span>Model</span> RSS feed
        </a>
      </div>
      {data?.first_observed_at && !data.items.length && (
        <div className="history-empty">No price changes observed.</div>
      )}
      {historyGroups(rows).map(({ items, rates }) => (
        <Entries
          key={items[0].id}
          items={items}
          rates={rates}
          latest={data?.last_price_change}
        />
      ))}
      {(newer || older) && (
        <form method="get" className="history-pages">
          <input type="hidden" name="panel" value="history" />
          {newer && (
            <Button
              type="submit"
              name="after"
              value={newer.after ?? ""}
              onClick={(event) => paginate(event, newer)}
            >
              <ChevronLeft size={15} aria-hidden />
              Newer changes
            </Button>
          )}
          {older && (
            <Button
              type="submit"
              name="before"
              value={older.before ?? ""}
              onClick={(event) => paginate(event, older)}
            >
              Older changes
              <ChevronRight size={15} aria-hidden />
            </Button>
          )}
        </form>
      )}
    </section>
  );
}
