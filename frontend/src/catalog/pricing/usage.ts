import type { EstimateCostParams, Offering, Rate } from "../../api/catalog";
import { usageUnit } from "../format";
import { fields } from "../rules";
import { compareResolutions, single } from "./condition-labels";

export type Usage = Omit<
  EstimateCostParams,
  "provider" | "upstream_id" | "route"
>;
export type Numeric = {
  [K in keyof Usage]-?: NonNullable<Usage[K]> extends number ? K : never;
}[keyof Usage];

const quantities = [
  ["input_tokens", "Uncached input tokens", "text/input/token"],
  ["output_tokens", "Output tokens", "text/output/token"],
  ["input_characters", "Input characters", "text/input/character"],
  ["output_characters", "Output characters", "text/output/character"],
  ["pages", "Document pages", "document/input/page"],
  ["input_images", "Input images", "image/input/image"],
  ["images", "Images", "image/output/image"],
  ["megapixels", "Output megapixels", "image/output/megapixel"],
  ["input_megapixels", "Input megapixels", "image/input/megapixel"],
  ["output_tiles", "Output tiles", "image/output/tile_512"],
  ["input_tiles", "Input tiles", "image/input/tile_512"],
  ["diffusion_steps", "Diffusion steps", "image/output/step"],
  ["image_input_tokens", "Image input tokens", "image/input/token"],
  ["image_output_tokens", "Image output tokens", "image/output/token"],
  ["audio_input_tokens", "Audio input tokens", "audio/input/token"],
  ["audio_output_tokens", "Audio output tokens", "audio/output/token"],
  ["audio_input_seconds", "Audio input seconds", "audio/input/second"],
  ["audio_output_seconds", "Audio output seconds", "audio/output/second"],
  ["video_input_tokens", "Video input tokens", "video/input/token"],
  ["video_output_tokens", "Video output tokens", "video/output/token"],
  ["video_input_seconds", "Input video seconds", "video/input/second"],
  [
    "video_megapixel_seconds",
    "Video megapixel-seconds",
    "video/output/megapixel_second",
  ],
  ["video_seconds", "Video seconds", "video/output/second"],
  ["video_tokens", "Billable video tokens", "video/request/token"],
  ["session_seconds", "Session seconds", "session/request/second"],
  [
    "video_session_seconds",
    "Session seconds with video",
    "video_session/request/second",
  ],
  ["standby_seconds", "Standby seconds", "standby/request/second"],
  ["client_messages", "Client messages", "session/request/message"],
  ["search_units", "Search units", "rerank/request/search_unit"],
  ["searches", "Web searches", "web_search/request/search"],
  ["maps_searches", "Map searches", "maps_search/request/search"],
  [
    "grounded_prompts",
    "Grounded prompts",
    "web_search/request/grounded_prompt",
  ],
  [
    "maps_grounded_prompts",
    "Maps grounded prompts",
    "maps_search/request/grounded_prompt",
  ],
  ["tool_calls", "Tool calls", "tool/request/request"],
] as const satisfies readonly (readonly [Numeric, string, string])[];

export const choices = [
  "service_tier",
  "completion_window",
  "protocol",
  "region",
  "resolution",
  "input_resolution",
  "quality",
  "mode",
  "style",
  "domain",
  "search_context_size",
] as const satisfies readonly (keyof Usage)[];
export const switches = [
  "streaming",
  "multilingual",
  "diarize",
  "keyterm",
  "redact",
  "detect_entities",
  "batch",
] as const satisfies readonly (keyof Usage)[];
export const flags = [
  "generate_audio",
  "input_video",
  "thinking",
  "voice_control",
  "speaker_labels",
  "websocket",
] as const satisfies readonly (keyof Usage)[];

function collect(tree: unknown, dimensions: Map<string, Set<string>>) {
  for (const [key, value] of fields(tree)) {
    if (key === "not") {
      collect(value, dimensions);
      if (single(single(value, "region"), "equals") === "global")
        dimensions.get("region")?.add("regional");
    } else if ((key === "all" || key === "any") && Array.isArray(value))
      value.forEach((child) => collect(child, dimensions));
    else {
      const options = dimensions.get(key) ?? new Set<string>();
      for (const [op, operand] of fields(value)) {
        if (op === "equals" && typeof operand === "string")
          options.add(operand);
        if (op === "in" && Array.isArray(operand))
          for (const option of operand)
            if (typeof option === "string") options.add(option);
      }
      dimensions.set(key, options);
    }
  }
}

function chargeKey(rate: Rate) {
  return [rate.modality, rate.direction, usageUnit(rate)].join("/");
}

export function usageFields(models: Offering[]) {
  const tariffs = models.flatMap((m) => [
    m.tariff,
    ...(m.routes ?? []).map((r) => r.tariff),
  ]);
  const rates = tariffs.flatMap((t) => t?.rates ?? []);
  const dimensions = new Map<string, Set<string>>();
  for (const t of tariffs)
    for (const rule of t?.multipliers ?? []) collect(rule.when, dimensions);
  for (const r of rates)
    for (const rule of [...(r.overrides ?? []), ...(r.multipliers ?? [])])
      collect(rule.when, dimensions);
  for (const name of ["resolution", "input_resolution"]) {
    const options = dimensions.get(name);
    if (options)
      dimensions.set(name, new Set([...options].sort(compareResolutions)));
  }
  const keys = new Set(rates.map(chargeKey));
  for (const rate of rates) {
    if (rate.unit === "tile_512_step") {
      keys.add("image/" + rate.direction + "/tile_512");
      keys.add("image/output/step");
    }
  }
  if (models.some((m) => m.prices)) {
    keys.add("text/input/token");
    keys.add("text/output/token");
  }
  const inputs = quantities.filter(
    ([key, , charge]) => keys.has(charge) || dimensions.has(key),
  );
  const defaults: Usage = { requests: 1 };
  if (keys.has("text/input/token")) defaults.input_tokens = 1000;
  if (keys.has("text/output/token")) defaults.output_tokens = 200;
  if (
    !defaults.input_tokens &&
    !defaults.output_tokens &&
    inputs.length &&
    !keys.has("image/output/step")
  )
    defaults[inputs[0][0]] = 1;
  const caches = rates
    .filter((r) => chargeKey(r) === "text/input/token")
    .flatMap((r) => [r.cache, ...(r.overrides ?? []).map((o) => o.cache)]);
  const writes = caches.flatMap((c) => [c?.write, c?.explicit?.write]);
  const durations = Array.from(
    new Set(writes.flatMap((w) => fields(w).map(([k]) => k))),
  );
  const extra: [Numeric, string][] = [];
  if (
    caches.some((c) => c?.read != null || c?.explicit?.read != null) ||
    models.some((m) => m.prices?.cache_read != null)
  )
    extra.push(["cache_read_tokens", "Cache read tokens"]);
  if (
    writes.some((w) => w != null) ||
    models.some((m) => m.prices?.cache_write != null)
  )
    extra.push(["cache_write_tokens", "Cache write tokens"]);
  if (caches.some((c) => c?.storage != null || c?.explicit?.storage != null))
    extra.push(["storage_token_hours", "Stored token-hours"]);
  if (
    rates.some(
      (r) =>
        r.modality === "image" &&
        (r.cache?.read != null ||
          r.overrides?.some((o) => o.cache?.read != null)),
    )
  )
    extra.push(["image_cached_tokens", "Cached image tokens"]);
  if (rates.some((r) => r.modality === "audio" && r.cache?.read != null))
    extra.push(["audio_cached_tokens", "Cached audio tokens"]);
  if (
    rates.some((r) => r.reasoning != null) ||
    models.some((m) => m.prices?.reasoning != null)
  )
    extra.push(["reasoning_tokens", "Reasoning tokens"]);
  if (dimensions.has("context"))
    extra.push(["context_tokens", "Total prompt tokens"]);
  if (dimensions.has("keyterms_prompt"))
    extra.push(["keyterms_prompt", "Key terms"]);
  if (
    rates.some((r) => r.modality === "web_search" && r.included_monthly != null)
  )
    extra.push(["searches_used", "Prior searches this month"]);
  if (
    rates.some(
      (r) => r.modality === "maps_search" && r.included_monthly != null,
    )
  )
    extra.push(["maps_searches_used", "Prior Maps searches this month"]);
  if (
    rates.some((r) => r.modality === "web_search" && r.included_daily != null)
  )
    extra.push(["grounded_prompts_used", "Prior grounded prompts today"]);
  if (
    rates.some((r) => r.modality === "maps_search" && r.included_daily != null)
  )
    extra.push([
      "maps_grounded_prompts_used",
      "Prior Maps grounded prompts today",
    ]);
  return {
    inputs,
    perSong: keys.size === 1 && keys.has("request/request/song"),
    defaults,
    extra,
    durations,
    dimensions,
    explicit: caches.some((c) => c?.explicit),
  };
}
