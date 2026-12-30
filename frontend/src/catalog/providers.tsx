import { useState, useEffect } from "react";
import Link from "next/link";
import { Braces, BookOpen, ChevronRight, Search } from "lucide-react";
import {
  getGetProviderUrl,
  type BrowseCatalogParams,
  type Provider,
  type Overview,
} from "../api/catalog";
import { ProviderIcon } from "./provider-icon";
import { label } from "./format";

export function ProviderDirectory({
  providers,
  loading,
}: {
  providers: Provider[];
  loading: boolean;
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(false);
  useEffect(() => setActive(true), []);
  const pending = loading && !providers.length;
  const term = query.toLowerCase().trim();
  const rows = providers.filter((p) =>
    [p.id, p.source_id, p.name].some((t) => t?.toLowerCase().includes(term)),
  );
  return (
    <>
      <div className="provider-search">
        <label className="search">
          <Search size={18} />
          <input
            type="search"
            placeholder="Search providers…"
            aria-label="Search providers"
            disabled={!active}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <span
          role="status"
          aria-label={loading ? "Loading providers" : undefined}
        >
          {pending ? (
            <span className="placeholder" />
          ) : (
            <>
              {rows.length} {rows.length === 1 ? "provider" : "providers"}
            </>
          )}
        </span>
      </div>
      {!loading && !rows.length && (
        <div className="notice">No matching providers</div>
      )}
      <div className="providers" aria-busy={pending}>
        {pending &&
          Array.from({ length: 12 }, (_, i) => (
            <div key={i} className="provider-loader" aria-hidden>
              <span className="placeholder symbol" />
              <span className="placeholder" />
              <span className="placeholder" />
            </div>
          ))}
        {rows.map(({ id, name, count }) => (
          <Link
            key={id}
            prefetch={false}
            href={"/providers/" + encodeURIComponent(id)}
          >
            <ProviderIcon id={id} />
            <strong>{name}</strong>
            <span>
              {count} {count === 1 ? "model" : "models"}
            </span>
            <ChevronRight size={16} />
          </Link>
        ))}
      </div>
    </>
  );
}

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
        <ProviderIcon id={info.id} />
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
          <a href={apiOrigin + getGetProviderUrl(info.id)}>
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
            <button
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
            </button>
          )}
        </div>
        {types.length > 0 && (
          <div className="provider-types" role="group" aria-label="Model types">
            {types.map(([kind, count]) => (
              <button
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
              </button>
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
        <span className="placeholder symbol logo" />
        <div>
          <span className="placeholder profile-name" />
          <span className="placeholder" />
        </div>
      </div>
      <div className="provider-facts">
        <span className="placeholder" />
        <span className="placeholder" />
      </div>
    </section>
  );
}
