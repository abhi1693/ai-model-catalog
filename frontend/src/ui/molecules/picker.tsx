"use client";
import { type ReactNode, useContext } from "react";
import { Select } from "@base-ui/react/select";
import { Check, ChevronDown, type LucideIcon, Search } from "lucide-react";
import { PopupContainer } from "../atoms/popup-container";

type Props<T extends string> = {
  name: string;
  icon?: LucideIcon;
  options: [T, string][];
  search?: { label: string; empty: string };
  renderIcon?: (value: T) => ReactNode;
  caption?: string;
  field?: {
    id: string;
    name: string;
    required?: boolean;
    invalid?: boolean;
  };
} & (
  | { multiple: true; value: T[]; choose: (selected: T[]) => void }
  | { multiple?: false; value: T; choose: (selected: T) => void }
);

export function Picker<T extends string>(props: Props<T>) {
  const { name, icon: Icon, options, search, renderIcon } = props;
  const container = useContext(PopupContainer);
  const items = options.map(([value, label]) => ({ value, label }));
  const parts = (
    <>
      <Select.Trigger
        id={props.field?.id}
        aria-label={name}
        aria-invalid={props.field?.invalid || undefined}
        aria-describedby={
          props.field?.invalid ? props.field.id + "-error" : undefined
        }
        className="picker"
      >
        {Icon && <Icon size={16} />}
        {props.multiple ? (
          <span className="picker-value">
            {props.caption ?? name}
            {props.value.length ? " (" + props.value.length + ")" : ""}
          </span>
        ) : (
          <Select.Value className="picker-value" />
        )}
        <Select.Icon>
          <ChevronDown size={15} />
        </Select.Icon>
      </Select.Trigger>
      <Select.Portal container={container}>
        <Select.Positioner
          className="picker-layer"
          sideOffset={6}
          align="start"
          alignItemWithTrigger={false}
          collisionPadding={8}
        >
          <Select.Popup
            className={search ? "picker-menu searchable" : "picker-menu"}
          >
            {search && (
              <div className="picker-search">
                <Search size={16} />
                <Select.Input
                  aria-label={search.label}
                  placeholder={search.label + "…"}
                />
              </div>
            )}
            {search && (
              <Select.Empty className="no-options">{search.empty}</Select.Empty>
            )}
            <Select.List className="option-list">
              {items.map(({ value, label }) => (
                <Select.Item
                  className="choice"
                  key={value}
                  value={value}
                  label={label}
                >
                  {renderIcon?.(value)}
                  <Select.ItemText>{label}</Select.ItemText>
                  <Select.ItemIndicator className="tick">
                    <Check size={15} />
                  </Select.ItemIndicator>
                </Select.Item>
              ))}
            </Select.List>
          </Select.Popup>
        </Select.Positioner>
      </Select.Portal>
    </>
  );
  if (props.multiple)
    return (
      <Select.Root
        multiple
        value={props.value}
        modal={false}
        items={items}
        onValueChange={props.choose}
      >
        {parts}
      </Select.Root>
    );
  const field = (
    <Select.Root
      name={props.field?.name}
      required={props.field?.required}
      value={props.value}
      modal={false}
      items={items}
      onValueChange={(item) => {
        if (item !== null) props.choose(item);
      }}
    >
      {parts}
    </Select.Root>
  );
  return search ? (
    <Select.FilterProvider autoHighlight>{field}</Select.FilterProvider>
  ) : (
    field
  );
}
