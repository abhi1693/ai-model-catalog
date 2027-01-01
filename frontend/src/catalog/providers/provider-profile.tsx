import { Button } from "../../ui/atoms/button";
import { Skeleton } from "../../ui/atoms/skeleton";
import { BookOpen, Braces } from "lucide-react";
import {
  type BrowseCatalogParams,
  getGetProviderUrl,
  type Overview,
} from "../../api/catalog";
import { ProviderIcon } from "./provider-icon";
import { label } from "../format";
export function ProviderProfile({
  apiOrigin,
  info,
  filters,
  change,
}: {
  apiOrigin: string;
  info: Overview;
  filters: BrowseCatalogParams;
  change: (f: BrowseCatalogParams) => void;
}) {
  const types = Object.entries(info.types).sort(([, a], [, b]) => b - a);
  return (
    <section className="provider-intro" aria-labelledby="provider-heading">
      <div className="provider-name">
        <ProviderIcon id={info.id} iconKey={info.icon_key} />
        <div>
          <h1 id="provider-heading">{info.name}</h1>
          <code>{info.id}</code>
        </div>
        <div className="provider-links">
          {info.doc?.startsWith("https://") && (
            <a href={info.doc} target="_blank" rel="noreferrer">
              <BookOpen size={15} />
              Documentation
            </a>
          )}
          <a
            href={apiOrigin + getGetProviderUrl(info.id)}
            target="_blank"
            rel="noreferrer"
          >
            <Braces size={15} />
            Provider JSON
          </a>
        </div>
      </div>
      <div className="provider-facts">
        <div className="provider-totals">
          <span>
            <b>{info.count}</b> {info.count === 1 ? "model" : "models"}
          </span>
          <span>
            <b>{info.priced}</b> with pricing
          </span>
          {info.deprecated > 0 && (
            <Button
              aria-pressed={filters.status === "deprecated"}
              onClick={() =>
                change({
                  ...filters,
                  status:
                    filters.status === "deprecated" ? undefined : "deprecated",
                  offset: undefined,
                })
              }
            >
              <b>{info.deprecated}</b> deprecated
            </Button>
          )}
        </div>
        {types.length > 0 && (
          <div className="provider-types" role="group" aria-label="Model types">
            {types.map(([kind, count]) => (
              <Button
                key={kind}
                aria-pressed={filters.type?.includes(kind) ?? false}
                onClick={() =>
                  change({
                    ...filters,
                    type: filters.type?.includes(kind) ? undefined : [kind],
                    offset: undefined,
                  })
                }
              >
                {label(kind)}
                <span>{count}</span>
              </Button>
            ))}
          </div>
        )}
      </div>
      {(info.protocols.length > 0 || !!info.env?.length) && (
        <div className="provider-setup">
          {info.protocols.length > 0 && (
            <div>
              <span>APIs</span>
              {info.protocols.map((p) => (
                <code key={p}>{p}</code>
              ))}
            </div>
          )}
          {!!info.env?.length && (
            <div>
              <span>Environment</span>
              {info.env.map((key) => (
                <code key={key}>{key}</code>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

export function ProviderProfileSkeleton() {
  return (
    <section
      className="provider-intro"
      role="status"
      aria-label="Loading provider"
    >
      <div className="provider-name">
        <Skeleton className="symbol logo" />
        <div>
          <Skeleton className="profile-name" />
          <Skeleton />
        </div>
      </div>
      <div className="provider-facts">
        <Skeleton />
        <Skeleton />
      </div>
    </section>
  );
}
