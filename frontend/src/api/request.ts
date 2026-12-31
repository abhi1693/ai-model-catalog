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

export function request<T>(url: string, options?: RequestInit): Promise<T>;
export async function request(
  url: string,
  options?: RequestInit,
): Promise<unknown> {
  const base =
    typeof window === "undefined"
      ? serverApi
      : document.documentElement.dataset.apiOrigin;
  if (!base) throw new Error("Missing catalog API origin");
  const timeout = AbortSignal.timeout(15000);
  const signal = options?.signal
    ? AbortSignal.any([timeout, options.signal])
    : timeout;
  const response: CatalogResponse = await fetch(base + url, {
    ...options,
    signal,
    cache: "no-store",
  });
  if (!response.ok) throw new ApiError(response.status);
  const format = response.headers.get("content-type")?.split(";")[0].trim();
  if (format === "application/rss+xml") return response.text();
  return response.json();
}
