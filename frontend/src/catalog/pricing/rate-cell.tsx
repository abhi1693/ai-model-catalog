import { Fragment } from "react";
import type { Offering } from "../../api/catalog";
import { label, price, rateLabel, rateUnit } from "../format";

export function RateCell({
  model,
  direction,
}: {
  model: Offering;
  direction: "input" | "output";
}) {
  if (model.pricing_status === "variable")
    return direction === "input" ? (
      <span className="plan-price">Variable</span>
    ) : null;
  if (model.access === "oauth_plan")
    return direction === "input" ? (
      <span className="plan-price">Subscription</span>
    ) : null;
  if (model.prices) return price(model.prices[direction]);
  const rates = (model.base_rates ?? model.tariff?.rates ?? []).filter(
    (rate) =>
      rate.direction === direction ||
      (direction === "output" && rate.direction === "request"),
  );
  if (!rates.length) return "—";
  return (
    <span className="metric-rates">
      {rates.map((rate) => {
        const key = rate.modality + rate.direction + rate.unit;
        if (rate.additional_unit_price != null) {
          return (
            <Fragment key={key}>
              <span>
                {price(rate.price)}
                <small>First megapixel</small>
              </span>
              <span>
                {price(rate.additional_unit_price)}
                <small>Additional megapixel</small>
              </span>
            </Fragment>
          );
        }
        const unit =
          rate.unit === "token" && rate.quantity === 1_000_000
            ? ""
            : " / " + rateUnit(rate);
        return (
          <span key={key} title={rateLabel(rate) + " per " + rateUnit(rate)}>
            {rate.require_match ? "From " : ""}
            {price(rate.price)}
            <small>
              {rate.modality !== "request" && label(rate.modality)}
              {unit}
            </small>
          </span>
        );
      })}
    </span>
  );
}
