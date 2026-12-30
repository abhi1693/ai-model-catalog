import type { ComponentProps } from "react";
import type { Offering } from "../api/catalog";
import { Badge } from "../ui/atoms/badge";
import { label } from "./format";

type Status = Offering["status"];
const tones: Partial<Record<Status, ComponentProps<typeof Badge>["tone"]>> = {
  active: "positive",
  preview: "caution",
  deprecated: "negative",
  retired: "negative",
};

export function StatusBadge({ status }: { status: Status }) {
  return <Badge tone={tones[status]}>{label(status)}</Badge>;
}
