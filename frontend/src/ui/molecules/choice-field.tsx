"use client";

import { lazy, useId, useState } from "react";
import { useHydrated } from "../atoms/use-hydrated";

const Picker = lazy(async () => ({
  default: (await import("./picker")).Picker<string>,
}));

type Props = {
  label: string;
  name: string;
  options: [string, string][];
  value: string;
  choose: (value: string) => void;
  requiredMessage?: string;
  className?: string;
};

export function ChoiceField({
  name,
  label,
  options,
  value,
  choose,
  requiredMessage,
  className = "",
}: Props) {
  const id = useId();
  const [invalid, setInvalid] = useState(false);
  const interactive = useHydrated();
  const required = !!requiredMessage;
  const classes = "form-field " + className;

  // The server-rendered form can submit ordinary radio values without scripts.
  // An unselected optional field must be omitted from the request.
  if (!interactive)
    return (
      <fieldset className={classes}>
        <legend>{label}</legend>
        <div className="choice-list">
          {options.map(([key, text]) =>
            key ? (
              <label key={key}>
                <input
                  type="radio"
                  name={name}
                  value={key}
                  defaultChecked={key === value}
                  required={required}
                />
                <span>{text}</span>
              </label>
            ) : (
              <span key={key}>{text}</span>
            ),
          )}
        </div>
      </fieldset>
    );

  return (
    <div
      className={classes}
      onInvalid={(event) => {
        event.preventDefault();
        setInvalid(true);
        document.getElementById(id)?.focus();
      }}
    >
      <label htmlFor={id}>{label}</label>
      <Picker
        field={{ id, name, required, invalid }}
        name={label}
        value={value}
        options={options}
        choose={(next) => {
          setInvalid(false);
          choose(next);
        }}
      />
      {invalid && (
        <span id={id + "-error"} role="alert">
          {requiredMessage}
        </span>
      )}
    </div>
  );
}
