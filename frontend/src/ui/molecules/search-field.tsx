import { Search } from "lucide-react";

type Props = {
  label: string;
  value: string;
  disabled?: boolean;
  onChange: (value: string) => void;
};

export function SearchField({ label, value, disabled, onChange }: Props) {
  return (
    <label className="search">
      <Search aria-hidden size={18} />
      <input
        type="search"
        aria-label={label}
        placeholder={label + "…"}
        disabled={disabled}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}
