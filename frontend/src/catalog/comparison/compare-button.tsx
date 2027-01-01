import { IconButton } from "../../ui/molecules/icon-button";
import { Check, Plus } from "lucide-react";
import type { Offering } from "../../api/catalog";
import { key } from "../format";
import type { SelectionProps } from "./comparison";
export function CompareButton({
  model,
  selection,
  restoring,
  setSelection,
}: SelectionProps & { model: Offering }) {
  const chosen = selection.some((m) => key(m) === key(model));
  const action = chosen ? "Remove from comparison" : "Add to comparison";
  const full = !chosen && selection.length >= 5;
  const hint = full ? "Choose up to five models" : action;
  return (
    <IconButton
      className="compare-button"
      title={restoring ? "Loading selected models" : hint}
      label={action}
      icon={chosen ? Check : Plus}
      aria-pressed={chosen}
      disabled={restoring || full}
      onClick={(event) => {
        event.stopPropagation();
        setSelection(
          chosen
            ? selection.filter((m) => key(m) !== key(model))
            : [...selection, model],
        );
      }}
    />
  );
}
