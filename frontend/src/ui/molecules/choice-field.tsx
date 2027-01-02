"use client";

import {
  type InvalidEvent,
  lazy,
  Suspense,
  useCallback,
  useId,
  useState,
} from "react";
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

  // A required field can fail validation before the picker chunk is ready.
  const focusInvalid = useCallback(
    (element: HTMLDivElement | null) => {
      if (element) document.getElementById(id)?.focus();
    },
    [id],
  );

  function reject(event: InvalidEvent) {
    event.preventDefault();
    setInvalid(true);
    document.getElementById(id)?.focus();
  }
  function update(next: string) {
    setInvalid(false);
    choose(next);
  }

  // The server-rendered form can submit ordinary radio values without scripts.
  // An unselected optional field must be omitted from the request.
  const radios = (
    <fieldset className={classes} onInvalid={reject}>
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
                onChange={() => update(key)}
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

  if (!interactive) return radios;

  // Keep the rest of the form usable while the picker loads.
  return (
    <Suspense fallback={radios}>
      <div
        className={classes}
        onInvalid={reject}
        ref={invalid ? focusInvalid : undefined}
      >
        <label htmlFor={id}>{label}</label>
        <Picker
          field={{ id, name, required, invalid }}
          name={label}
          value={value}
          options={options}
          choose={update}
        />
        {invalid && (
          <span id={id + "-error"} role="alert">
            {requiredMessage}
          </span>
        )}
      </div>
    </Suspense>
  );
}
