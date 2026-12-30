import { IndexPage } from "../../catalog/index-page";
import { metadata } from "../../catalog/site";
export const dynamic = "force-dynamic";
export function generateMetadata() {
  return metadata(
    "AI providers · AI Model Catalog",
    "Browse model offerings and token prices by API provider.",
    "/providers",
  );
}
export default function Page() {
  return <IndexPage section="Providers" />;
}
