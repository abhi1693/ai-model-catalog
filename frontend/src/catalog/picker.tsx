import { ProviderIcon } from "./provider-icon";
import { Select } from "@base-ui/react/select";
import { Check, ChevronDown, Search, type LucideIcon } from "lucide-react";

type Props<T extends string> = {
  name: string;
  icon?: LucideIcon;
  options: [T, string][];
  logos?: boolean;
  caption?: string;
} & (
  | { multiple: true; value: T[]; choose: (selected: T[]) => void }
  | { multiple?: false; value: T; choose: (selected: T) => void }
);

export function Picker<T extends string>(props: Props<T>) {
  const { name, icon: Icon, options, logos } = props;
  const items = options.map(([value, label]) => ({ value, label }));
  const parts = (
    <>
      <Select.Trigger aria-label={name} className="picker">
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
      <Select.Portal>
        <Select.Positioner
          className="picker-layer"
          sideOffset={6}
          align="start"
          alignItemWithTrigger={false}
          collisionPadding={8}
        >
          <Select.Popup
            className={logos ? "picker-menu searchable" : "picker-menu"}
          >
            {logos && (
              <div className="picker-search">
                <Search size={16} />
                <Select.Input
                  aria-label="Search providers"
                  placeholder="Search providers…"
                />
              </div>
            )}
            {logos && (
              <Select.Empty className="no-options">
                No providers found
              </Select.Empty>
            )}
            <Select.List className="option-list">
              {items.map(({ value, label }) => (
                <Select.Item
                  className="choice"
                  key={value}
                  value={value}
                  label={label}
                >
                  {logos &&
                    (value ? (
                      <ProviderIcon id={value} />
                    ) : (
                      Icon && <Icon size={17} />
                    ))}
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
  return logos ? (
    <Select.FilterProvider autoHighlight>{field}</Select.FilterProvider>
  ) : (
    field
  );
}
