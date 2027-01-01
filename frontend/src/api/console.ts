const levels = { DEBUG: 10, INFO: 20, WARNING: 30, ERROR: 40 };
type Level = keyof typeof levels;
type Outcome =
  | "success"
  | "cancelled"
  | "timeout"
  | "http_error"
  | "decode_error"
  | "network_error"
  | "missing_origin";

function consoleSettings() {
  const level = process.env.CATALOG_LOG_LEVEL?.toUpperCase();
  const format = process.env.CATALOG_LOG_FORMAT;
  const logLevel: Level =
    level === "DEBUG" || level === "WARNING" || level === "ERROR"
      ? level
      : "INFO";
  return {
    logLevel,
    logFormat: format?.toLowerCase() === "plain" ? "plain" : "json",
  };
}

// A request URL may contain user input in both its query and its path.
function routeTemplate(url: string) {
  if (url.startsWith("/v1/providers/")) return "/v1/providers/{provider}.json";
  if (url.startsWith("/v1/shards/")) return "/v1/shards/{provider}.json";
  const [path] = url.split(/[?#]/, 1);
  return /^\/v1\/(?:browse|changes(?:\.rss)?|compare|estimate|model|replacements|search|(?:catalog|deprecations|index|models|paths|providers|schema)\.json)$/.test(
    path,
  )
    ? path
    : "unmatched";
}

function severity(outcome: Outcome, status?: number): Level {
  if (outcome === "cancelled") return "DEBUG";
  if (outcome === "success") return "INFO";
  if (outcome === "http_error" && status && status < 500) return "WARNING";
  return "ERROR";
}

export function logRequest(
  url: string,
  started: number,
  response: Response | undefined,
  outcome: Outcome,
) {
  if (typeof window !== "undefined") return;
  const { logLevel, logFormat } = consoleSettings();
  const level = severity(outcome, response?.status);
  if (levels[level] < levels[logLevel]) return;

  const id = response?.headers.get("x-request-id");
  const timestamp = new Date().toISOString();
  const fields = {
    runtime: "server",
    route: routeTemplate(url),
    outcome,
    status: response?.status ?? null,
    duration_ms: Math.round((performance.now() - started) * 100) / 100,
    request_id: id && /^[a-f0-9]{32}$/.test(id) ? id : null,
  };
  const message =
    logFormat === "plain"
      ? [
          timestamp,
          level,
          "frontend",
          "api.request",
          ...Object.entries(fields).map(([key, value]) => `${key}=${value}`),
        ].join(" ")
      : JSON.stringify({
          timestamp,
          level,
          service: "frontend",
          event: "api.request",
          ...fields,
        });
  // React replays server console calls in the browser during development.
  if (process.env.NODE_ENV === "development") {
    const stream =
      level === "ERROR" || level === "WARNING"
        ? process.stderr
        : process.stdout;
    stream.write(message + "\n");
    return;
  }
  if (level === "WARNING") console.warn(message);
  else if (level === "ERROR") console.error(message);
  else if (level === "DEBUG") console.debug(message);
  else console.info(message);
}
