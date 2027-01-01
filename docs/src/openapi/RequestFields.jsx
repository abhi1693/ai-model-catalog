import React, { useId, useState } from "react";
import { flushSync } from "react-dom";
import { Search, X } from "lucide-react";
import { DateTimeField } from "../../../frontend/src/ui/molecules/date-time-field";
import { Picker } from "../../../frontend/src/ui/molecules/picker";
import styles from "./TryIt.module.css";

// A blank control omits an optional query parameter. Keep 0 and false.
function valueSchema(schema) {
  return schema.anyOf?.find((item) => item.type !== "null") ?? schema;
}

function lines(value) {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

export function parameters(data, form) {
  const values = Object.fromEntries(form);
  for (const { name, schema } of data.parameters) {
    if (valueSchema(schema).type === "array")
      values[name] = lines(values[name]);
  }
  return values;
}

function arrayMessage(field, { minItems, maxItems }) {
  const count = lines(field.value).length;
  if (minItems && count < minItems)
    return "Enter at least " + minItems + " values, one per line.";
  if (maxItems && count > maxItems)
    return "Enter at most " + maxItems + " values, one per line.";
  return "";
}

function Parameter({ parameter, hidden }) {
  const id = useId();
  const { name, required } = parameter;
  const schema = valueSchema(parameter.schema);
  const { type, format } = schema;
  const [selected, choose] = useState("");
  const [error, setError] = useState("");
  const choices =
    schema.enum ?? (type === "boolean" ? ["true", "false"] : null);
  const timestamp = format === "date-time";
  const numeric = type === "integer" || type === "number";
  const hint = [
    required && "Required",
    timestamp && "UTC",
    type === "array" && "One value per line",
  ]
    .filter(Boolean)
    .join(" · ");
  const label = (
    <>
      <span>{name}</span>
      {hint && <small>{hint}</small>}
    </>
  );
  const props = {
    id,
    name,
    required,
    autoComplete: "off",
    "aria-invalid": !!error || undefined,
    "aria-describedby": error ? id + "-error" : undefined,
    onInvalid(event) {
      event.preventDefault();
      const input = event.currentTarget;
      setError(input.validationMessage);
      if (input === input.form.querySelector("input:invalid, textarea:invalid"))
        input.focus();
    },
    onChange({ currentTarget: field }) {
      if (type === "array")
        field.setCustomValidity(arrayMessage(field, schema));
      setError("");
    },
  };
  const wide =
    timestamp || type === "array" || name === "q" || name === "upstream_id";
  if (timestamp)
    return (
      <div hidden={hidden} className={styles.wide}>
        <DateTimeField name={name} label={label} required={required} seconds />
      </div>
    );
  let control;
  if (choices) {
    const options = [
      ["", required ? "Choose a value" : "Not set"],
      ...choices.map((value) => [String(value), String(value)]),
    ];
    control = (
      <Picker
        name={name}
        field={{ id, name, required }}
        value={selected}
        choose={choose}
        options={options}
      />
    );
  } else if (type === "array") {
    control = <textarea {...props} rows={3} spellCheck={false} />;
  } else if (numeric) {
    control = (
      <input
        {...props}
        type="number"
        min={schema.minimum}
        max={schema.maximum}
        step={type === "integer" ? 1 : "any"}
        inputMode={type === "integer" ? "numeric" : "decimal"}
      />
    );
  } else {
    control = (
      <input
        {...props}
        type={name === "q" ? "search" : "text"}
        minLength={schema.minLength}
        maxLength={schema.maxLength}
        spellCheck={false}
      />
    );
  }
  return (
    <div hidden={hidden} className={wide ? styles.wide : undefined}>
      <label htmlFor={id}>{label}</label>
      {control}
      {error && (
        <span id={id + "-error"} role="alert">
          {error}
        </span>
      )}
    </div>
  );
}

export default function RequestFields({ data, pending }) {
  const fields = data.parameters;
  const [query, setQuery] = useState("");
  const filter = query.trim().toLowerCase();
  const matches = (parameter) => parameter.name.includes(filter);
  if (!fields.length)
    return (
      <div className={styles.formPane}>This request has no parameters.</div>
    );
  return (
    <section
      className={styles.formPane}
      aria-label="Request parameters"
      onInvalidCapture={() => {
        // Reveal the input before its invalid handler moves focus.
        if (filter) flushSync(() => setQuery(""));
      }}
    >
      <div className={styles.heading}>
        <h3>Parameters</h3>
        {!fields.some((item) => item.required) && <small>All optional</small>}
      </div>
      {fields.length > 16 && (
        <div className={styles.filter}>
          <Search size={16} aria-hidden />
          <input
            type="search"
            aria-label="Filter parameters"
            placeholder="Filter parameters"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {query && (
            <button
              type="button"
              aria-label="Clear parameter filter"
              onClick={() => setQuery("")}
            >
              <X size={15} aria-hidden />
            </button>
          )}
        </div>
      )}
      <fieldset disabled={pending}>
        {fields.map((parameter) => (
          <Parameter
            key={parameter.name}
            parameter={parameter}
            hidden={!matches(parameter)}
          />
        ))}
        {!fields.some(matches) && <small>No matching parameters</small>}
      </fieldset>
    </section>
  );
}
