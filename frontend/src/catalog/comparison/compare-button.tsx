import { IconButton } from "../../ui/molecules/icon-button";
import { Check, Plus } from "lucide-react";
import type { Offering } from "../../api/catalog";
import { key } from "../format";
import type { SelectionProps } from "./comparison";
export function CompareButton({
  model,
  selection,
  setSelection,
}: SelectionProps & { model: Offering }) {
  const chosen = selection.some((m) => key(m) === key(model));
  const action = chosen ? "Remove from comparison" : "Add to comparison";
  const full = !chosen && selection.length >= 5;
  return (
    <IconButton
      className="compare-button"
      title={full ? "Choose up to five models" : action}
      label={action}
      icon={chosen ? Check : Plus}
      aria-pressed={chosen}
      disabled={full}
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
