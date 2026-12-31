import { isIPv4 } from "node:net";

// Accept literal local addresses only. A DNS name beginning with 10 or 192.168
// may point anywhere, so a prefix match alone is insufficient.
export function localOrigin(
  host: string | null | undefined,
  protocol?: string | null,
) {
  const match = host?.match(/^([^:]+)(?::([1-9]\d{0,4}))?$/);
  if (!match || Number(match[2]) > 65535) return;
  const address = match[1];
  const scheme = protocol === "https" ? "https" : "http";
  if (address === "localhost" || address === "127.0.0.1")
    return scheme + "://" + host;
  if (!isIPv4(address)) return;
  const [first, second] = address.split(".").map(Number);
  if (
    first === 10 ||
    (first === 172 && second >= 16 && second <= 31) ||
    (first === 192 && second === 168)
  )
    return scheme + "://" + host;
}
