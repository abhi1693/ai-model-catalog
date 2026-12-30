import { ArrowUp, ArrowDown, ArrowUpDown } from "lucide-react";
import { Button } from "../atoms/button";

type Props = {
  label: string;
  direction?: "ascending" | "descending";
  onSort?: () => void;
};

export function SortHeading({ label, direction, onSort }: Props) {
  const Icon = !direction
    ? ArrowUpDown
    : direction === "ascending"
      ? ArrowUp
      : ArrowDown;
  return (
    <th aria-sort={direction}>
      {onSort ? (
        <Button onClick={onSort}>
          {label}
          <Icon aria-hidden size={13} />
        </Button>
      ) : (
        label
      )}
    </th>
  );
}
