import type { ReactNode } from "react";
import { SortHeading } from "../molecules/sort-heading";

type Props = {
  label: string;
  loading: boolean;
  columns: {
    label: string;
    direction?: "ascending" | "descending";
    onSort?: () => void;
  }[];
  actionLabel: string;
  children: ReactNode;
  footer?: ReactNode;
};

export function ResultsTable({
  label,
  loading,
  columns,
  actionLabel,
  children,
  footer,
}: Props) {
  return (
    <div className="panel">
      <table aria-label={label} aria-busy={loading}>
        <thead>
          <tr>
            {columns.map((column) => (
              <SortHeading key={column.label} {...column} />
            ))}
            <th aria-label={actionLabel} />
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
      {footer}
    </div>
  );
}
