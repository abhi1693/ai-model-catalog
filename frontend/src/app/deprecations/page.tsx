import { IndexPage } from "../../catalog/index-page";
import { metadata } from "../../catalog/site";
export const dynamic = "force-dynamic";
export function generateMetadata() {
  return metadata(
    "Model retirements and replacements · AI Model Catalog",
    "Find deprecated models, shutdown dates and provider-recommended alternatives.",
    "/deprecations",
  );
}
export default function Page() {
  return <IndexPage section="Deprecations" />;
}
