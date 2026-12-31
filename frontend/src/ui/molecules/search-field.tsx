import { Search, X } from "lucide-react";
import { useRef } from "react";
import { IconButton } from "./icon-button";

type Props = {
  label: string;
  value: string;
  disabled?: boolean;
  onChange: (value: string) => void;
};

export function SearchField({ label, value, disabled, onChange }: Props) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="search">
      <Search aria-hidden size={18} />
      <input
        ref={input}
        type="search"
        aria-label={label}
        placeholder={label + "…"}
        disabled={disabled}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      {value && !disabled && (
        <IconButton
          label="Clear search"
          className="clear-search"
          icon={X}
          onClick={() => {
            onChange("");
            input.current?.focus();
          }}
        />
      )}
    </div>
  );
}
