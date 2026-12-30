import type { ComponentProps } from "react";
import type { LucideIcon } from "lucide-react";
import { Button } from "../atoms/button";

type Props = Omit<ComponentProps<typeof Button>, "children" | "aria-label"> & {
  label: string;
  icon: LucideIcon;
  size?: number;
};

export function IconButton({
  label,
  icon: Icon,
  size = 16,
  className = "icon",
  ...props
}: Props) {
  return (
    <Button {...props} className={className} aria-label={label}>
      <Icon aria-hidden size={size} />
    </Button>
  );
}
