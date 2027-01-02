import type {
  BaseRate,
  Offering,
  OfferingCapabilities,
  OfferingParameters,
  Rate,
} from "../api/catalog";

export function rateLimitMessage(seconds?: number) {
  return seconds
    ? `Too many requests. Try again in ${seconds} ${seconds === 1 ? "second" : "seconds"}.`
    : "Too many requests.";
}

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

export function rateLabel(rate: BaseRate, field: string = rate.direction) {
  const charge = field.toLowerCase();
  if (rate.modality === charge)
    return rate.unit === "song" ? "Song generation" : label(charge);
  return label(rate.modality) + " " + charge;
}

export function steppedPrice(rate: BaseRate) {
  if (rate.additional_unit_price == null) return;
  return (
    price(rate.price) +
    " per first output megapixel and " +
    price(rate.additional_unit_price) +
    " per additional output megapixel"
  );
}

export function missingRates(model: Offering) {
  if (model.listed_prices)
    return model.listed_prices.basis === "energy_cap"
      ? "Billing depends on measured energy. The listed token prices cap the cost of a request."
      : "Billing depends on measured energy. Speed lane charges can exceed the listed token prices.";
  if (model.pricing_status === "variable")
    return model.variable_reason === "provider_reported"
      ? "The provider reports the final charge. Listed token prices are estimates."
      : "Pricing depends on which models handle the request.";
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
    const sameUnit =
      rates.every((rate) => rate.additional_unit_price == null) &&
      new Set(rates.map(rateUnit)).size === 1;
    const fees = rates.map((rate) => {
      const stepped = steppedPrice(rate);
      if (stepped) return stepped;
      const amount = (rate.require_match ? "From " : "") + price(rate.price);
      const charge =
        rate.modality === "request" ? "" : " " + rateLabel(rate).toLowerCase();
      return amount + charge + (sameUnit ? "" : " per " + rateUnit(rate));
    });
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

export function billingUnit(unit: string, quantity: number) {
  if (unit === "tile_512_step")
    return "512 × 512 " + (quantity === 1 ? "tile" : "tiles") + " per step";
  if (unit === "tile_512")
    return "512 × 512 " + (quantity === 1 ? "tile" : "tiles");
  if (unit === "step")
    return quantity === 1 ? "diffusion step" : "diffusion steps";
  const name =
    unit === "megapixel_second"
      ? "megapixel-second"
      : unit.replaceAll("_", " ");
  if (quantity === 1) return name;
  return name + (name === "search" ? "es" : "s");
}

// Durations and their minimums are supplied in seconds, including when
// a provider quotes a rate per minute or hour.
export function usageUnit({ unit = "token" }: Rate) {
  return unit === "hour" || unit === "minute" ? "second" : unit;
}

export function minimumUnit(rate: Rate) {
  return billingUnit(usageUnit(rate), Number(rate.minimum));
}

export function rateUnit(rate: BaseRate) {
  const unit = billingUnit(rate.unit ?? "token", rate.quantity);
  if (rate.quantity === 1) return unit;
  const count =
    rate.quantity === 1_000_000 ? "1M" : rate.quantity.toLocaleString("en-US");
  return count + " " + unit;
}
