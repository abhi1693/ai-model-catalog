import { publicApiOrigin } from "../../api/endpoints";
import {
  indexText,
  modelText,
  sourceText,
  plainText,
} from "../../catalog/markdown";
import { origin, snapshot } from "../../catalog/site";
export async function GET() {
  const base = await origin();
  const catalog = await snapshot();
  const api = publicApiOrigin(base);
  return plainText(
    [
      indexText(base),
      sourceText(catalog.sources),
      ...catalog.models.map((model) => modelText(base, model, "##", api)),
    ].join("\n\n") + "\n",
  );
}
