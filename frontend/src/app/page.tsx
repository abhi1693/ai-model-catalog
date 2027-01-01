import { type PageProps, pageQuery } from "../catalog/page-options";
import "../catalog/browse/listings.css";
import { IndexPage } from "../catalog/index-page";
import { metadata } from "../catalog/site";
export const dynamic = "force-dynamic";
export function generateMetadata() {
  return metadata(
    "AI Model Catalog · Compare model prices and capabilities",
    "Compare prices per million tokens, supported parameters, context limits and deprecation notices across AI providers.",
    "/",
  );
}
export default async function Page(props: PageProps) {
  return <IndexPage query={await pageQuery(props)} section="Models" />;
}
