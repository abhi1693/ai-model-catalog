import type { ChangeDetail } from "../../api/catalog";

export type ActivityField = ChangeDetail & {
  group?: { route: string; first: boolean };
};

// Count individual changes against the two-line preview. A route addition,
// removal or unchanged move is itself the change.
export function activityFields(detail: ChangeDetail): ActivityField[] {
  if (
    !detail.route_changes?.length ||
    (detail.after !== "Updated" && detail.after !== "Rates changed")
  )
    return [detail];
  const fields = detail.route_changes;
  const unit = fields[0].unit;
  if (fields.length > 1 && unit && fields.every((d) => d.unit === unit)) {
    return fields.map((field, i) => ({
      ...field,
      kind: detail.kind,
      group: { route: detail.label, first: i === 0 },
    }));
  }
  return fields.map((field) => ({
    ...field,
    kind: detail.kind,
    label: detail.label + " · " + field.label,
  }));
}

function routeFields(detail: ChangeDetail, details: ChangeDetail[]) {
  if (!detail.route_changes?.some((field) => field.label === "Source"))
    return detail;
  // The API also reports this URL as a publisher change with a short host.
  const separate = details.some(
    (d) =>
      d.kind === "evidence" &&
      (d.label === "Price source" ||
        d.label === detail.label + " price source"),
  );
  if (!separate) return detail;
  return {
    ...detail,
    route_changes: detail.route_changes.filter(
      (field) => field.label !== "Source",
    ),
  };
}

// The API preserves each attribution. Share a row only when both changed
// between the same two sources in this observation.
export function displayDetails(rows: ChangeDetail[]) {
  const details = rows.map((d) => routeFields(d, rows));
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
