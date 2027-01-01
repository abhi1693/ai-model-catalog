import { publicApiOrigin } from "../../api/endpoints";
import {
  indexText,
  modelText,
  plainText,
  sourceText,
} from "../../catalog/markdown";
import { downloadFailure, origin, snapshot } from "../../catalog/site";
export async function GET() {
  const base = await origin();
  const catalog = await snapshot().catch(downloadFailure);
  if (catalog instanceof Response) return catalog;
  const api = publicApiOrigin(base);
  return plainText(
    [
      indexText(base),
      sourceText(catalog.sources),
      ...catalog.models.map((model) => modelText(base, model, "##", api)),
    ].join("\n\n") + "\n",
  );
}
