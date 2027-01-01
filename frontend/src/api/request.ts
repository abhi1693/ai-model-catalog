import { logRequest } from "./console";
import { serverApi } from "./endpoints";

// Only generated operations know the shape of a successful JSON response.
interface CatalogResponse extends Response {
  json(): Promise<unknown>;
}

export class ApiError extends Error {
  readonly retryAfter?: number;

  constructor(
    readonly status: number,
    retryAfter?: string | null,
  ) {
    super("Catalog request failed (" + status + ")");
    if (status === 429 && retryAfter && /^[1-9]\d{0,5}$/.test(retryAfter))
      this.retryAfter = Number(retryAfter);
  }
}

export function rateLimit(error: unknown) {
  if (error instanceof ApiError && error.status === 429) return error;
}

async function readResponse(response: CatalogResponse) {
  if (!response.ok)
    throw new ApiError(response.status, response.headers.get("retry-after"));
  const format = response.headers.get("content-type")?.split(";")[0].trim();
  return format === "application/rss+xml" ? response.text() : response.json();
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
      // Keep SSR out of the Next data cache. Browser reads must revalidate.
      cache: typeof window === "undefined" ? "no-store" : "no-cache",
    });
    result = await readResponse(response);
  } catch (error) {
    logRequest(url, started, response, failure(signal, response));
    throw error;
  }
  logRequest(url, started, response, "success");
  return result;
}
