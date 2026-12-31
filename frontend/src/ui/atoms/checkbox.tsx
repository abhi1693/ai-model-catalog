import { Check } from "lucide-react";

type Props = {
  label: string;
  name: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
};

export function Checkbox({ label, name, checked, onChange }: Props) {
  return (
    <label className="check-field">
      <span>
        <input
          type="checkbox"
          name={name}
          checked={checked}
          onChange={(event) => onChange(event.currentTarget.checked)}
        />
        <Check aria-hidden size={14} strokeWidth={3} />
      </span>
      {label}
    </label>
  );
}
