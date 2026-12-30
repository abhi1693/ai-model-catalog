"use client";
import { Collapsible } from "@base-ui/react/collapsible";
import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

export function ProtocolOptions({ children }: { children: ReactNode }) {
  return (
    <Collapsible.Root className="protocol-options">
      <Collapsible.Trigger>
        Protocol options
        <ChevronDown size={14} />
      </Collapsible.Trigger>
      <Collapsible.Panel>{children}</Collapsible.Panel>
    </Collapsible.Root>
  );
}
