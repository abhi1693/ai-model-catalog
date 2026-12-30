import { ChevronLeft, ChevronRight } from "lucide-react";
import { IconButton } from "./icon-button";

type Props = {
  offset: number;
  total: number;
  count: number;
  pageSize: number;
  onChange: (offset: number) => void;
};

export function Pagination({
  offset,
  total,
  count,
  pageSize,
  onChange,
}: Props) {
  if (!offset && total <= pageSize) return null;
  return (
    <div className="pager">
      {offset + 1}–{offset + count} of {total.toLocaleString("en-US")}
      <IconButton
        label="Previous page"
        icon={ChevronLeft}
        disabled={!offset}
        onClick={() => onChange(Math.max(offset - pageSize, 0))}
      />
      <IconButton
        label="Next page"
        icon={ChevronRight}
        disabled={offset + pageSize >= total}
        onClick={() => onChange(offset + pageSize)}
      />
    </div>
  );
}
