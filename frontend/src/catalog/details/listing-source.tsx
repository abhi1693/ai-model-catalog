import { Clock3, ExternalLink } from "lucide-react";
import type { Offering, Source } from "../../api/catalog";
import { modelPath } from "../format";
import { OriginBadge, publisher } from "../source-origin";

export function ListingSource({
  model: m,
  sources,
  preview = false,
}: {
  model: Offering;
  sources: Source[];
  preview?: boolean;
}) {
  const url = URL.canParse(m.source) ? new URL(m.source) : null;
  const source = sources.find((s) => s.url === m.source);
  return (
    <>
      <span className="origin">
        {preview && (
          <a className="external" href={modelPath(m)}>
            Full specs
          </a>
        )}
        {preview && <span>Listing source</span>}
        <OriginBadge origin={publisher(source, m.provider)} />
        {url?.protocol === "https:" ? (
          <a
            className="external"
            href={m.source}
            target="_blank"
            rel="noreferrer"
          >
            {source?.name.trim() || "Model listing on " + url.hostname}
            <ExternalLink size={13} aria-hidden />
          </a>
        ) : (
          <span>Unavailable</span>
        )}
      </span>
      {source?.checked_at && (
        <time
          title={"Checked " + source.checked_at}
          dateTime={source.checked_at}
        >
          <Clock3 size={13} aria-hidden />
          {source.stale && "Stale · "}
          {new Date(source.checked_at).toLocaleString("en-US", {
            timeZone: "UTC",
            month: "short",
            day: "numeric",
            hour: "numeric",
            minute: "2-digit",
            hour12: false,
          })}{" "}
          UTC
        </time>
      )}
    </>
  );
}
