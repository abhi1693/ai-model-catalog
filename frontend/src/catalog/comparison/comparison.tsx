import { costFields } from "../pricing/use-workload-options";
import { Button } from "../../ui/atoms/button";
import { IconButton } from "../../ui/molecules/icon-button";
import { useToggle } from "../use-page-options";
import { Columns2, X } from "lucide-react";
import type { Offering } from "../../api/catalog";
import { key } from "../format";
import { ProviderIcon } from "../providers/provider-icon";
import dynamic from "next/dynamic";

const CompareDialog = dynamic(
  () => import("./compare-dialog").then((module) => module.CompareDialog),
  { ssr: false },
);

export type SelectionProps = {
  restoring?: boolean;
  selection: Offering[];
  setSelection: (next: Offering[]) => void;
};

export function Comparison({ selection, setSelection }: SelectionProps) {
  const [open, setOpen] = useToggle("dialog", "compare");
  if (!selection.length) return null;
  return (
    <>
      <div role="group" aria-label="Selected models" className="compare-bar">
        <div className="selected-models">
          {selection.map((m) => (
            <Button
              key={key(m)}
              title={m.provider_name + " · " + m.name}
              aria-label={"Remove " + m.name + " from comparison"}
              onClick={() =>
                setSelection(selection.filter((other) => key(other) !== key(m)))
              }
            >
              <ProviderIcon id={m.provider} iconKey={m.provider_icon_key} />
              <span>{m.name}</span>
              <X size={12} />
            </Button>
          ))}
        </div>
        <Button
          className="compare-action"
          disabled={selection.length < 2}
          onClick={() => setOpen(true)}
        >
          <Columns2 size={16} />
          Compare {selection.length}{" "}
          {selection.length === 1 ? "model" : "models"}
        </Button>
        <IconButton
          label="Clear comparison"
          icon={X}
          onClick={() => setSelection([])}
        />
      </div>
      {open && selection.length > 1 && (
        <CompareDialog
          selection={selection}
          close={() => setOpen(false, ["estimate", ...costFields])}
        />
      )}
    </>
  );
}
