import { type PageProps, pageQuery } from "../../catalog/page-options";
import "../../catalog/providers/providers.css";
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
export default async function Page(props: PageProps) {
  return <IndexPage query={await pageQuery(props)} section="Providers" />;
}
