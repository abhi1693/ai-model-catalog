import { useId, useRef, useState } from "react";
import { ChevronDown, ChevronLeft, ChevronRight, Rss } from "lucide-react";
import {
  type Change,
  type ChangeDetail,
  type ChangePage,
  type ChangeValue,
  getGetChangesRssUrl,
  type Offering,
  useListChanges,
} from "../../api/catalog";
import { Button } from "../../ui/atoms/button";
import { RetryMessage } from "../../ui/molecules/retry-message";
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
  if (route?.after === "Added" || route?.after === "Removed") {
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
            {row.before != null && <span>{row.before} → </span>}
            <strong>{row.after ?? "Not listed"}</strong>
            {row.unit && " " + row.unit}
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

function Update({ item }: { item: Change }) {
  const [all, setAll] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  const prices = item.details.filter((d) => d.kind === "price");
  const other = item.details.filter((d) => d.kind !== "price");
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
                <span data-action={row.after}>{row.after}</span>
              </div>
              <Groups changes={row.route_changes} route={row} />
            </div>
          ),
      )}
      {more > 0 && (
        <Button aria-expanded={all} onClick={() => setAll(!all)}>
          {all
            ? "Show fewer rates"
            : "Show " + more + " more rate" + (more === 1 ? "" : "s")}
          <ChevronDown size={14} aria-hidden />
        </Button>
      )}
      {other.length > 0 && (
        <>
          <Button
            aria-expanded={expanded}
            aria-controls={id}
            onClick={() => setExpanded(!expanded)}
          >
            {other.length} other {other.length === 1 ? "change" : "changes"}
            <ChevronDown size={14} aria-hidden />
          </Button>
          <div id={id} hidden={!expanded}>
            <Details rows={other} />
          </div>
        </>
      )}
    </div>
  );
}

function Observations({ page }: { page: ChangePage }) {
  if (!page.first_observed_at)
    return <span>No verified observations yet.</span>;
  const latest = page.last_price_change;
  return (
    <div className="history-summary">
      <span>First observed {timestamp(page.first_observed_at)}</span>
      {latest && latest !== page.items[0]?.observed_at && (
        <span>Latest change {timestamp(latest)}</span>
      )}
    </div>
  );
}

export function PriceHistory({
  filters,
  api,
}: {
  filters: Pick<Offering, "provider" | "upstream_id">;
  api: string;
}) {
  const panel = useRef<HTMLElement>(null);
  const [cursors, setCursors] = useState<number[]>([]);
  const { data, isError, refetch } = useListChanges(
    {
      ...filters,
      kind: "price",
      compact: true,
      before: cursors.at(-1),
      limit: 5,
    },
    { query: { retry: false } },
  );
  function paginate(next: number[]) {
    setCursors(next);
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
        {data && <Observations page={data} />}
        {!data && !isError && <span role="status">Loading history…</span>}
        {isError && (
          <RetryMessage inline retry={() => void refetch()}>
            Could not load price history.
          </RetryMessage>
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
      {data?.items.map((item) => (
        <div key={item.id} className="history-entry">
          <div className="history-date">
            {timestamp(item.observed_at, "split")}
            {item.observed_at === data.last_price_change && <span>Latest</span>}
          </div>
          <Update item={item} />
        </div>
      ))}
      {(cursors.length > 0 || data?.has_more) && (
        <div className="history-pages">
          {cursors.length > 0 && (
            <Button onClick={() => paginate(cursors.slice(0, -1))}>
              <ChevronLeft size={15} aria-hidden />
              Newer changes
            </Button>
          )}
          {data?.has_more && (
            <Button
              onClick={() =>
                paginate([...cursors, data.items[data.items.length - 1].id])
              }
            >
              Older changes
              <ChevronRight size={15} aria-hidden />
            </Button>
          )}
        </div>
      )}
    </section>
  );
}
