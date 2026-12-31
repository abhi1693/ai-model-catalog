import { Check } from "lucide-react";
import type { Offering } from "../../api/catalog";
import { label, supportedNames } from "../format";

function SupportList({
  title,
  names,
  preview,
}: {
  title: "Capabilities" | "Parameters";
  names: string[];
  preview: boolean;
}) {
  if (!names.length) return null;
  const Heading = preview ? "h3" : "h2";
  return (
    <>
      <Heading>{title}</Heading>
      <ul className="flags" aria-label={title}>
        {names.map((name) => (
          <li key={name}>
            {preview && <Check size={15} aria-hidden />}
            {title === "Parameters" ? <code>{name}</code> : label(name)}
          </li>
        ))}
      </ul>
    </>
  );
}

export function ModelSupport({
  model,
  preview = false,
}: {
  model: Offering;
  preview?: boolean;
}) {
  return (
    <>
      <SupportList
        title="Capabilities"
        names={supportedNames(model.capabilities)}
        preview={preview}
      />
      {model.capabilities?.reasoning !== false &&
        !!model.reasoning_efforts?.length && (
          <div className="efforts">
            <span>Reasoning effort</span>
            <ul aria-label="Reasoning effort">
              {model.reasoning_efforts.map((value) => (
                <li key={value}>{label(value)}</li>
              ))}
            </ul>
          </div>
        )}
      <SupportList
        title="Parameters"
        names={supportedNames(model.parameters)}
        preview={preview}
      />
    </>
  );
}
