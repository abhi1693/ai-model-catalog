import { displayDetails } from "./display-details";
import { useExpanded } from "../use-page-options";
import { useId } from "react";
import {
  ArrowLeftRight,
  CalendarDays,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ChevronsLeftRight,
  Clock3,
  Eye,
  FileText,
  SlidersHorizontal,
} from "lucide-react";
import type {
  Change,
  ChangeDetail,
  ChangeKindsItem,
  ChangePage,
  ListChangesKind,
} from "../../api/catalog";
import { Button } from "../../ui/atoms/button";
import { ProviderIcon } from "../providers/provider-icon";
import { modelPath } from "../format";
import { SourceChange } from "../source-origin";

export const types = {
  listed: { name: "First seen in catalog", tag: "First seen", icon: Eye },
  price: { name: "Pricing", tag: "Pricing", icon: ArrowLeftRight },
  schedule: { name: "Scheduled rates", tag: "Scheduled rate", icon: Clock3 },
  lifecycle: { name: "Availability", tag: "Availability", icon: CheckCircle2 },
  limits: { name: "Limits", tag: "Limits", icon: ChevronsLeftRight },
  capabilities: {
    name: "Capabilities",
    tag: "Capabilities",
    icon: SlidersHorizontal,
  },
  evidence: { name: "Sources", tag: "Sources", icon: FileText },
} satisfies Record<
  ChangeKindsItem,
  { name: string; tag: string; icon: typeof Clock3 }
>;

const dateFormat = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

export function timestamp(when: string, layout?: "split" | "date" | "time") {
  const date = new Date(when);
  if (Number.isNaN(date.getTime())) return when;
  if (layout === "date")
    return <time dateTime={when}>{dateFormat.format(date)}</time>;
  const clock = date.toISOString().slice(11, 16) + " UTC";
  if (layout === "time") return <time dateTime={when}>{clock}</time>;
  return (
    <time dateTime={when}>
      {dateFormat.format(date)}{" "}
      {layout === "split" ? <span>{clock}</span> : "· " + clock}
    </time>
  );
}

function Detail({ detail: d }: { detail: ChangeDetail }) {
  if (d.before_origin || d.after_origin) {
    return (
      <div className="activity-field">
        <span className="field-label">{d.label}</span> <SourceChange row={d} />
      </div>
    );
  }
  return (
    <div className="activity-field">
      <span className="field-label">{d.label}</span>{" "}
      {d.before != null && (
        <>
          <span className="field-previous">
            {d.before}
            {d.unit && !d.after && <small> {d.unit}</small>}
          </span>
          {" → "}
        </>
      )}
      <strong>{d.after ?? (d.unit ? "Unpriced" : "Not listed")}</strong>
      {d.unit && d.after && <small> {d.unit}</small>}
    </div>
  );
}

export function ChangeDetails({
  item,
  kind,
}: {
  item: Change;
  kind?: ListChangesKind;
}) {
  const [open, toggle] = useExpanded("expanded", item.id);
  const id = useId();
  const details = displayDetails(item.details);
  const ordered = kind
    ? [
        ...details.filter((d) => d.kind === kind),
        ...details.filter((d) => d.kind !== kind),
      ]
    : details;
  const more = ordered.slice(2);
  return (
    <div className="activity-details">
      {ordered.slice(0, 2).map((d, i) => (
        <Detail detail={d} key={i} />
      ))}
      {more.length > 0 && (
        <>
          <div id={id} hidden={!open}>
            {more.map((d, i) => (
              <Detail detail={d} key={i} />
            ))}
          </div>
          <Button aria-expanded={open} aria-controls={id} onClick={toggle}>
            {open ? "Show less" : "Show " + more.length + " more"}{" "}
            <ChevronDown size={14} aria-hidden />
          </Button>
        </>
      )}
    </div>
  );
}

function Type({ kind }: { kind?: ChangeKindsItem }) {
  const entry = kind && Object.hasOwn(types, kind) ? types[kind] : undefined;
  const { tag, icon: Icon } = entry ?? { tag: "Update", icon: FileText };
  return (
    <span className={entry ? "activity-tag tag-" + kind : "activity-tag"}>
      <Icon size={13} aria-hidden />
      {tag}
    </span>
  );
}

function Update({
  item,
  kind,
  iconKey,
}: {
  item: Change;
  kind?: ListChangesKind;
  iconKey?: string;
}) {
  const identity = item.provider + "/" + item.upstream_id;
  const primary = kind ?? item.kinds[0] ?? item.details[0]?.kind;
  return (
    <li>
      <a href={modelPath(item)} className="activity-model">
        <ProviderIcon id={item.provider} iconKey={iconKey} />
        <span>
          <strong>{item.name}</strong>
          <code>
            {item.name === item.upstream_id ? item.provider : identity}
          </code>
        </span>
      </a>
      <div className="activity-meta">
        <div className="activity-tags">
          <Type kind={primary} />
          {item.kinds
            .filter((k) => k !== primary && k !== "evidence")
            .map((k) => (
              <Type key={k} kind={k} />
            ))}
        </div>
        {timestamp(item.observed_at, "time")}
      </div>
      <ChangeDetails item={item} kind={kind} />
      <ChevronRight size={17} aria-hidden className="activity-arrow" />
    </li>
  );
}

export function Activity({
  items,
  kind,
  icons,
}: {
  icons?: ChangePage["provider_icons"];
  items: Change[];
  kind?: ListChangesKind;
}) {
  const groups = new Map<string, Change[]>();
  for (const item of items) {
    const day =
      new Date(item.observed_at).toJSON()?.slice(0, 10) ?? item.observed_at;
    const rows = groups.get(day) ?? [];
    rows.push(item);
    groups.set(day, rows);
  }
  return (
    <div className="activity">
      {[...groups].map(([day, rows]) => (
        <section key={day}>
          <h2>
            <CalendarDays size={16} aria-hidden />
            {timestamp(day, "date")}
          </h2>
          <ol>
            {rows.map((item) => (
              <Update
                key={item.id}
                item={item}
                kind={kind}
                iconKey={icons?.[item.provider]}
              />
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}
