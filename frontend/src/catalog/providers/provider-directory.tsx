import { Skeleton } from "../../ui/atoms/skeleton";
import { SearchField } from "../../ui/molecules/search-field";
import { ResultCount } from "../../ui/molecules/result-count";
import { useState } from "react";
import { useHydrated } from "../../ui/atoms/use-hydrated";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import type { Provider } from "../../api/catalog";
import { ProviderIcon } from "./provider-icon";
export function ProviderDirectory({
  providers,
  loading,
}: {
  providers: Provider[];
  loading: boolean;
}) {
  const [query, setQuery] = useState("");
  const active = useHydrated();
  const pending = loading && !providers.length;
  const term = query.toLowerCase().trim();
  const rows = providers.filter((p) =>
    [p.id, p.source_id, p.name].some((t) => t?.toLowerCase().includes(term)),
  );
  return (
    <>
      <div className="provider-search">
        <SearchField
          label="Search providers"
          value={query}
          disabled={!active}
          onChange={setQuery}
        />
        <ResultCount
          noun="provider"
          loading={loading}
          count={pending ? undefined : rows.length}
        />
      </div>
      {!loading && !rows.length && (
        <div className="notice">No matching providers</div>
      )}
      <div className="providers" aria-busy={pending}>
        {pending &&
          Array.from({ length: 12 }, (_, i) => (
            <div key={i} className="provider-loader" aria-hidden>
              <Skeleton className="symbol" />
              <Skeleton />
              <Skeleton />
            </div>
          ))}
        {rows.map(({ id, name, count, icon_key }) => (
          <Link
            key={id}
            prefetch={false}
            href={"/providers/" + encodeURIComponent(id)}
          >
            <ProviderIcon id={id} iconKey={icon_key} />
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
