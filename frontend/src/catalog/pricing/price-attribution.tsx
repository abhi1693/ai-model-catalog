import { ExternalLink } from "lucide-react";
import type { Offering, Source } from "../../api/catalog";
import { timestamp } from "../changes/activity";
import { OriginBadge, publisher } from "../source-origin";

function currentSource(model: Offering) {
  if (model.price_review || model.access === "oauth_plan") return null;
  const priced = model.routes?.filter((route) => route.tariff) ?? [];
  return (
    model.price_source ??
    (priced.length && priced.every((route) => route.source === priced[0].source)
      ? priced[0].source
      : undefined)
  );
}

export function PriceAttribution({
  model,
  sources,
  chargeSource,
}: {
  model: Offering;
  sources: Source[];
  chargeSource?: string;
}) {
  const url = chargeSource ?? currentSource(model);
  if (!url) return null;
  const reviewed = model.price_review && url === model.price_source;
  const source = reviewed
    ? undefined
    : sources.find((item) => item.url === url);
  return (
    <div
      className="price-attribution"
      role="group"
      aria-label={
        chargeSource ? "Estimate price source" : "Current price source"
      }
    >
      <span className="price-publisher">
        <OriginBadge origin={publisher(source, model.provider)} />
        <a className="external" href={url} target="_blank" rel="noreferrer">
          {reviewed ? "Reviewed price" : (source?.name ?? "Price source")}{" "}
          <ExternalLink size={12} aria-hidden />
        </a>
      </span>
      {source && (
        <span className="price-checked">
          {source.stale && <strong className="price-conflict">Stale · </strong>}
          {source.checked_at ? (
            <>Checked {timestamp(source.checked_at)}</>
          ) : (
            "No successful check"
          )}
        </span>
      )}
    </div>
  );
}
