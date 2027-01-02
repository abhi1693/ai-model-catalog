import { ArrowRight, BadgeCheck } from "lucide-react";
import type { ChangeValue, Source, SourceOrigin } from "../api/catalog";
import { Badge } from "../ui/atoms/badge";

export function publisher(source: Source | undefined, provider: string) {
  if (source?.origin === "official" && source.provider !== provider) return;
  return source?.origin;
}

export function OriginBadge({ origin }: { origin?: SourceOrigin }) {
  if (!origin) return null;
  return (
    <span className="source-origin">
      <Badge tone={origin === "official" ? "positive" : "neutral"}>
        {origin === "official" ? "Official" : "Third party"}
      </Badge>
    </span>
  );
}

export function SourceChange({ row }: { row: ChangeValue }) {
  return (
    <span className="source-change">
      {(["before", "after"] as const).map((side) => {
        const origin = side === "before" ? row.before_origin : row.after_origin;
        return (
          <span
            className="source-side"
            key={side}
            role="group"
            aria-label={side === "before" ? "Previous source" : "New source"}
          >
            <span>{row[side] ?? "No source"}</span>
            {origin && (
              <span className="source-kind" data-origin={origin}>
                {origin === "official" ? (
                  <>
                    <BadgeCheck aria-hidden size={13} />
                    Official
                  </>
                ) : (
                  "Third party"
                )}
              </span>
            )}
          </span>
        );
      })}
      <ArrowRight size={16} aria-hidden />
    </span>
  );
}
