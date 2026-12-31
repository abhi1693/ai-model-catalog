import type {
  BaseRate,
  Offering,
  OfferingCapabilities,
  OfferingParameters,
} from "../api/catalog";

export const capabilities = {
  reasoning: "Reasoning",
  vision: "Vision",
  tools: "Tools",
  structured_outputs: "Structured outputs",
  streaming: "Streaming",
};

export function supportedNames(
  flags?: OfferingCapabilities | OfferingParameters,
) {
  return Object.entries(flags ?? {})
    .filter(([, enabled]) => enabled)
    .map(([name]) => name)
    .sort((a, b) => a.localeCompare(b, "en"));
}

export function price(value?: string | null) {
  return value == null
    ? "—"
    : "$" +
        Number(value).toLocaleString("en-US", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 12,
        });
}

export function tokens(value?: number | null) {
  if (!value) return "—";
  return Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

export function label(name: string) {
  const text =
    name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ");
  return text.replace(/\b(json|ttl|pdf|api|sdk)\b/gi, (part) =>
    part.toUpperCase(),
  );
}

export function missingRates(model: Offering) {
  if (
    model.pricing_status !== "partial" ||
    !model.missing_components?.length ||
    !model.priced_components?.length
  )
    return;
  return "Missing rates · " + label(model.missing_components.join(", "));
}

export function key(model: Offering) {
  return model.provider + "/" + model.upstream_id;
}

export function sameModelId(model: Offering) {
  return (
    model.canonical_id === model.upstream_id ||
    model.canonical_id === key(model)
  );
}

export function modelPath(model: Pick<Offering, "provider" | "upstream_id">) {
  return (
    "/models/" +
    encodeURIComponent(model.provider) +
    "/" +
    model.upstream_id.split("/").map(encodeURIComponent).join("/")
  );
}

export function describe(model: Offering) {
  const parts = [
    model.name + " from " + model.provider_name + " (" + model.status + ").",
  ];
  if (model.prices)
    parts.push(
      price(model.prices.input) +
        " input and " +
        price(model.prices.output) +
        " output per million tokens in USD.",
    );
  else if (model.tariff?.rates?.length) {
    const rates = model.tariff.rates;
    const sameUnit = new Set(rates.map(rateUnit)).size === 1;
    const fees = rates.map(
      (rate) =>
        [
          (rate.require_match ? "From " : "") + price(rate.price),
          rate.modality.replaceAll("_", " "),
          rate.direction,
        ].join(" ") + (sameUnit ? "" : " per " + rateUnit(rate)),
    );
    parts.push(
      new Intl.ListFormat("en").format(fees) +
        (sameUnit ? " per " + rateUnit(rates[0]) : "") +
        " in USD.",
    );
  }
  if (model.context)
    parts.push(model.context.toLocaleString("en-US") + " token context.");
  if (model.retirement)
    parts.push(
      (model.status === "retired" ? "Retired " : "Retires ") +
        model.retirement +
        ".",
    );
  if (model.replacements?.length)
    parts.push(
      "Recommended alternatives include " + model.replacements.join(", ") + ".",
    );
  return parts.join(" ");
}

export function rateUnit(rate: BaseRate) {
  const unit = (rate.unit ?? "token").replaceAll("_", " ");
  if (rate.quantity === 1) return unit;
  const count =
    rate.quantity === 1_000_000 ? "1M" : rate.quantity.toLocaleString("en-US");
  return count + " " + unit + (unit === "search" ? "es" : "s");
}
