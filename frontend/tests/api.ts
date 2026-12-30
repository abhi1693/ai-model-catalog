const host = new URL(process.env.BASE_URL ?? "http://127.0.0.1:3000");
host.port = "8100";
export const apiOrigin = process.env.TEST_API_ORIGIN ?? host.origin;
