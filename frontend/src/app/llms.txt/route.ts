import { indexText, plainText } from "../../catalog/markdown";
import { origin } from "../../catalog/site";
export async function GET() {
  return plainText(indexText(await origin()));
}
