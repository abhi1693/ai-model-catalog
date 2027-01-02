"use client";

import { useOption, useToggle } from "../use-page-options";
import type { Offering } from "../../api/catalog";
import { Button } from "../../ui/atoms/button";
import { adjustmentLabel, ruleLabel } from "./condition-labels";
import { rateGroups } from "./condition-rows";

function Switch({
  label,
  options,
  value,
  select,
}: {
  label: string;
  options: string[];
  value: number;
  select: (index: number) => void;
}) {
  return (
    <div className="condition-switch" role="group" aria-label={label}>
      {options.map((name, i) => (
        <Button key={name} aria-pressed={i === value} onClick={() => select(i)}>
          {name}
        </Button>
      ))}
    </div>
  );
}

export function RateTable({
  group,
  single,
  suffix,
}: {
  suffix: string;
  single: boolean;
  group: ReturnType<typeof rateGroups>[number];
}) {
  const [choice, setChoice] = useOption("band" + suffix);
  const band =
    choice && group.tables[Number(choice)] ? Number(choice) : group.selected;
  const [showCache, setCache] = useToggle("charges" + suffix, "cache");
  const [all, setAll] = useToggle("all_rates" + suffix);
  const { items, header, schedule, sameExplicit, reasoning } =
    group.tables[band];
  const hasCache = items.some((row) => row.cache.size > 0);
  const hasPrices = items.some((row) => row.cells.size > 0);
  const cache = hasCache && (!hasPrices || showCache);
  const field = cache ? "cache" : "cells";
  const rows = items.filter((row) => row[field].size);
  const columns = [...new Set(rows.flatMap((row) => [...row[field].keys()]))];
  const ranks = [
    "Input",
    "Output",
    "Reasoning",
    "Read",
    "Without input video",
    "With input video",
    "Without audio",
    "With audio",
  ];
  const rank = (name: string) =>
    ranks.includes(name) ? ranks.indexOf(name) : ranks.length;
  columns.sort((a, b) => rank(a) - rank(b));
  const missing = rows.some((row) => row[field].size < columns.length);
  const name = group.name + (cache ? " cache rates" : " rates");
  const count = 6;
  return (
    <div className="rate-group">
      <div className="condition-bar">
        {single ? (
          <h2 id="condition-title">
            Pricing conditions{" "}
            <small>
              {group.name} · USD per {group.unit}
            </small>
          </h2>
        ) : (
          <h3>
            {group.name} <small>USD per {group.unit}</small>
          </h3>
        )}
        {hasCache && hasPrices && (
          <Switch
            label={group.name + " charges"}
            options={["Token rates", "Cache rates"]}
            value={showCache ? 1 : 0}
            select={(i) => setCache(i === 1)}
          />
        )}
      </div>
      {group.options && (
        <div className="condition-filter">
          <span>
            {group.picker === "Prompt size" ? "Prompt tokens" : group.picker}
          </span>
          <Switch
            label={group.picker}
            options={group.options}
            value={band}
            select={(i) => setChoice(i === group.selected ? "" : String(i))}
          />
        </div>
      )}
      <div className="pricing condition-table">
        <table aria-label={name}>
          <thead>
            <tr>
              <th scope="col">{header}</th>
              {columns.map((column) => (
                <th scope="col" key={column}>
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, all ? undefined : count).map((row, i) => (
              <tr key={i}>
                <th scope="row">
                  {row.title}
                  {row.current && <span className="current-rate">Current</span>}
                  {row.detail && <small>{row.detail}</small>}
                </th>
                {columns.map((column) => (
                  <td key={column}>{row[field].get(column) ?? "—"}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length > count && (
          <Button aria-expanded={all} onClick={() => setAll(!all)}>
            {all
              ? "Show fewer rates"
              : "Show " +
                (rows.length - count) +
                " more rate" +
                (rows.length - count === 1 ? "" : "s")}
          </Button>
        )}
      </div>
      {schedule && <p>Peak hours · {schedule}</p>}
      {!cache && reasoning && <p>Reasoning tokens use the output rate.</p>}
      {cache && columns.some((k) => k.includes("Storage")) && (
        <p>
          Storage is priced per {group.unit.replace(/tokens?$/, "token-hours")}.
        </p>
      )}
      {cache && sameExplicit && (
        <p>Explicit cache reads and writes use the same rates.</p>
      )}
      {missing && <p>— No separate rate listed for this condition.</p>}
    </div>
  );
}

export function PricingConditions({ model }: { model: Offering }) {
  const groups = rateGroups(model);
  const adjustments = [
    ...(model.tariff?.multipliers ?? []).map((rule) => ({
      rule,
      scope: "base rates",
    })),
    ...(model.tariff?.rates ?? []).flatMap((rate) =>
      (rate.multipliers ?? []).map((rule) => ({
        rule,
        scope: rate.modality.replaceAll("_", " ") + " " + rate.direction,
      })),
    ),
  ];
  if (!groups.length && !adjustments.length) return null;
  return (
    <section className="conditions" aria-labelledby="condition-title">
      {groups.length !== 1 && <h2 id="condition-title">Pricing conditions</h2>}
      <div>
        {groups.map((group, index) => (
          <RateTable
            key={group.name + group.unit}
            group={group}
            single={groups.length === 1}
            suffix={index ? "_" + (index + 1) : ""}
          />
        ))}
        {!!adjustments.length && (
          <div className="adjustments">
            {groups.length > 0 && <h3>Rate adjustments</h3>}
            {adjustments.map(({ rule, scope }, i) => {
              const { title, detail } = ruleLabel(rule.when);
              return (
                <div key={i}>
                  <div>
                    {title}
                    {detail && <small>{detail}</small>}
                  </div>
                  <strong>{adjustmentLabel(rule.factor, scope)}</strong>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
