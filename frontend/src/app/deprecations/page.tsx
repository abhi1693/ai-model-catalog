import { type PageProps, pageQuery } from "../../catalog/page-options";
import "../../catalog/browse/listings.css";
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
export default async function Page(props: PageProps) {
  return <IndexPage query={await pageQuery(props)} section="Deprecations" />;
}
