import { Skeleton } from "../../ui/atoms/skeleton";
export function ModelRowSkeleton({ columns }: { columns: readonly string[] }) {
  return (
    <tr className="row-loader" inert>
      {columns.map((column) => (
        <td key={column}>
          {column === "Provider" ? (
            <div className="line">
              <Skeleton className="symbol" />
              <Skeleton />
            </div>
          ) : column === "Capabilities" ? (
            <div className="tags">
              <Skeleton />
              <Skeleton />
            </div>
          ) : (
            <>
              <Skeleton />
              {column === "Model" && <Skeleton />}
            </>
          )}
        </td>
      ))}
      <td>
        <Skeleton className="symbol" />
      </td>
    </tr>
  );
}
