import type { ChangeDetail } from "../../api/catalog";

// The API preserves each attribution. Share a row only when both changed
// between the same two sources in this observation.
export function displayDetails(details: ChangeDetail[]) {
  const price = details.find(
    (d) => d.kind === "evidence" && d.label === "Price source",
  );
  if (!price) return details;
  const listing = details.find(
    (d) =>
      d.kind === "evidence" &&
      d.label === "Listing source" &&
      d.before === price.before &&
      d.after === price.after &&
      d.before_origin === price.before_origin &&
      d.after_origin === price.after_origin,
  );
  if (!listing) return details;
  return details
    .filter((d) => d !== listing)
    .map((d) =>
      d === price ? { ...d, label: "Price and listing source" } : d,
    );
}
