import { NextResponse, type NextRequest } from "next/server";

// Keep normal document and React navigation on the HTML route.
export function proxy(request: NextRequest) {
  const pathname = request.nextUrl.pathname;
  const suffix = pathname.endsWith(".md");
  const accept = request.headers.get("accept") ?? "";
  const markdown = accept.split(",").some((item) => {
    const [type, ...params] = item.trim().toLowerCase().split(";");
    return (
      type === "text/markdown" &&
      !params.some((p) => /^\s*q=0(?:\.0*)?$/.test(p))
    );
  });
  if (!suffix && (!markdown || request.headers.has("rsc"))) {
    const response = NextResponse.next();
    response.headers.append("Vary", "Accept");
    return response;
  }
  const url = request.nextUrl.clone();
  const path = suffix ? pathname.slice(0, -3) : pathname;
  url.pathname = path.replace(/^\/models\//, "/markdown/");
  url.search = "";
  return NextResponse.rewrite(url);
}

export const config = { matcher: "/models/:path*" };
