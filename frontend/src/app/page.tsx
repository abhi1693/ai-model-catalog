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
export default function Page() {
  return <IndexPage section="Models" />;
}
