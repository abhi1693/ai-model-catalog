import { getModel } from "../../../../api/catalog";
import { ApiError } from "../../../../api/request";
import { modelPath } from "../../../../catalog/format";
import { modelText, sourceText } from "../../../../catalog/markdown";
import {
  downloadFailure,
  origin,
  serverOptions,
} from "../../../../catalog/site";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ provider: string; id: string[] }> },
) {
  const { provider, id } = await params;
  const upstream_id = id.join("/");
  try {
    const base = await origin();
    const {
      models: [model],
      sources,
    } = await getModel({ provider, upstream_id }, await serverOptions());
    return new Response(
      modelText(base, model) + "\n\n" + sourceText(sources) + "\n",
      {
        headers: {
          "Content-Type": "text/markdown; charset=utf-8",
          Vary: "Accept",
          "X-Content-Type-Options": "nosniff",
          Link: "<" + base + modelPath(model) + '>; rel="canonical"',
        },
      },
    );
  } catch (error) {
    if (error instanceof ApiError && error.status === 404)
      return new Response("Unknown model", { status: 404 });
    return downloadFailure(error);
  }
}
