import { notFound } from "next/navigation";
import { publicApiOrigin } from "../../../api/endpoints";
import { policies } from "../../../catalog/footer/policies";
import { policyLinks } from "../../../catalog/footer/policies/links";
import { CatalogLayout } from "../../../catalog/layout";
import { docsUrl, metadata, origin } from "../../../catalog/site";
import "./legal.css";

type Props = { params: Promise<{ policy: string }> };

async function getPolicy({ params }: Props) {
  const { policy } = await params;
  return policies.find(({ slug }) => slug === policy) ?? notFound();
}

export async function generateMetadata(props: Props) {
  const { title, description, slug } = await getPolicy(props);
  return metadata(title + " · WardnAI", description, "/legal/" + slug);
}

export default async function Page(props: Props) {
  const { title, Content } = await getPolicy(props);
  const site = await origin();
  return (
    <CatalogLayout
      site={site}
      section="Legal"
      standalone
      apiOrigin={publicApiOrigin(site)}
    >
      <article className="legal-page">
        <h1>{title}</h1>
        <Content links={policyLinks(docsUrl(site), "catalog")} />
      </article>
    </CatalogLayout>
  );
}
