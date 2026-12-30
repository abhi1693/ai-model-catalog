import { IndexPage } from "../../../catalog/index-page";
import { metadata, firstPage } from "../../../catalog/site";
import { notFound } from "next/navigation";

type Props = { params: Promise<{ provider: string }> };
export async function generateMetadata({ params }: Props) {
  const { provider } = await params;
  const model = (await firstPage(provider, false)).models[0];
  if (!model) notFound();
  return metadata(
    model.provider_name + " models · AI Model Catalog",
    "Compare " +
      model.provider_name +
      " model prices, context limits, supported parameters and lifecycle notices.",
    "/providers/" + encodeURIComponent(provider),
  );
}
export default async function Page({ params }: Props) {
  return <IndexPage section="Models" provider={(await params).provider} />;
}
