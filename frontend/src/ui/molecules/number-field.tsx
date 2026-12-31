"use client";

import { useId, useState } from "react";

type Props = {
  label: string;
  name: string;
  value?: number;
  placeholder: string;
  min: number;
  max: number;
  decimal: boolean;
  required: boolean;
  onChange: (value?: number) => void;
};

export function NumberField({
  label,
  name,
  value,
  placeholder,
  min,
  max,
  decimal,
  required,
  onChange,
}: Props) {
  const id = useId();
  const [error, setError] = useState("");
  return (
    <div className="form-field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="number"
        className="field-input"
        name={name}
        min={min}
        max={max}
        required={required}
        step={decimal ? "any" : 1}
        inputMode={decimal ? "decimal" : "numeric"}
        value={value ?? ""}
        placeholder={placeholder}
        aria-invalid={!!error || undefined}
        aria-describedby={error ? id + "-error" : undefined}
        onInvalid={(event) => {
          event.preventDefault();
          const input = event.currentTarget;
          setError(input.validationMessage);
          input.focus();
        }}
        onChange={(event) => {
          const input = event.currentTarget;
          setError("");
          onChange(input.value === "" ? undefined : input.valueAsNumber);
        }}
      />
      {error && (
        <span role="alert" id={id + "-error"}>
          {error}
        </span>
      )}
    </div>
  );
}
