import { logRequest } from "./console";
import { serverApi } from "./endpoints";

// Only generated operations know the shape of a successful JSON response.
interface CatalogResponse extends Response {
  json(): Promise<unknown>;
}

export class ApiError extends Error {
  constructor(readonly status: number) {
    super("Catalog request failed (" + status + ")");
  }
}

function failure(signal: AbortSignal, response?: Response) {
  if (signal.aborted) {
    const reason: unknown = signal.reason;
    return reason instanceof DOMException && reason.name === "TimeoutError"
      ? "timeout"
      : "cancelled";
  }
  if (!response) return "network_error";
  return response.ok ? "decode_error" : "http_error";
}

export function request<T>(url: string, options?: RequestInit): Promise<T>;
export async function request(
  url: string,
  options?: RequestInit,
): Promise<unknown> {
  const started = performance.now();
  const base =
    typeof window === "undefined"
      ? serverApi
      : document.documentElement.dataset.apiOrigin;
  if (!base) {
    logRequest(url, started, undefined, "missing_origin");
    throw new Error("Missing catalog API origin");
  }
  const timeout = AbortSignal.timeout(15000);
  const signal = options?.signal
    ? AbortSignal.any([timeout, options.signal])
    : timeout;
  let response: CatalogResponse | undefined;
  let result: unknown;
  try {
    response = await fetch(base + url, {
      ...options,
      signal,
      cache: "no-store",
    });
    if (!response.ok) throw new ApiError(response.status);
    const format = response.headers.get("content-type")?.split(";")[0].trim();
    result =
      format === "application/rss+xml"
        ? await response.text()
        : await response.json();
  } catch (error) {
    logRequest(url, started, response, failure(signal, response));
    throw error;
  }
  logRequest(url, started, response, "success");
  return result;
}
