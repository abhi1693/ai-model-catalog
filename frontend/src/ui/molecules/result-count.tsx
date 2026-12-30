import { Skeleton } from "../atoms/skeleton";

export function ResultCount({
  count,
  noun,
  loading,
}: {
  count: number | undefined;
  noun: string;
  loading: boolean;
}) {
  return (
    <span
      role="status"
      aria-label={loading ? "Loading " + noun + "s" : undefined}
    >
      {count === undefined ? (
        <Skeleton />
      ) : (
        <>
          {count.toLocaleString("en-US")} {noun}
          {count === 1 ? "" : "s"}
        </>
      )}
    </span>
  );
}
