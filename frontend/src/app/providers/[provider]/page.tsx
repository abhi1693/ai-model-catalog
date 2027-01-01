import { type PageProps, pageQuery } from "../../../catalog/page-options";
import "../../../catalog/browse/listings.css";
import { ApiError } from "../../../api/request";
import { IndexPage } from "../../../catalog/index-page";
import { firstPage, metadata } from "../../../catalog/site";
import { notFound } from "next/navigation";

type Props = { params: Promise<{ provider: string }> };
export async function generateMetadata({ params }: Props) {
  const { provider } = await params;
  const result = await firstPage(provider, false);
  if (result instanceof ApiError)
    return metadata(
      "Provider · AI Model Catalog",
      "Provider models, pricing and capabilities.",
      "/providers/" + encodeURIComponent(provider),
    );
  const model = result.models[0];
  if (!model) notFound();
  return metadata(
    model.provider_name + " models · AI Model Catalog",
    "Compare " +
      model.provider_name +
      " model prices, context limits, supported parameters and lifecycle notices.",
    "/providers/" + encodeURIComponent(provider),
  );
}
export default async function Page({ params, ...props }: Props & PageProps) {
  return (
    <IndexPage
      query={await pageQuery(props)}
      section="Models"
      provider={(await params).provider}
    />
  );
}
