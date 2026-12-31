import type { Offering, Rate, Source } from "../../src/api/catalog";

export const provider = {
  name: "Example",
  url: "https://example.org/catalog",
  checked_at: "2027-01-01T00:00:00Z",
  stale: false,
} satisfies Source;

export function model(fields: Partial<Offering> = {}): Offering {
  return {
    provider: "example",
    provider_name: provider.name,
    upstream_id: "lab/pro",
    name: "Pro",
    status: "active",
    source: provider.url,
    ...fields,
  };
}

export function rate(fields: Partial<Rate> = {}): Rate {
  return {
    modality: "text",
    direction: "input",
    price: "1",
    quantity: 1_000_000,
    ...fields,
  };
}
