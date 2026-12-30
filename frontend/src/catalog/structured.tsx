export function collection(
  name: string,
  url: string,
  items: { name: string; url: string }[],
  total = items.length,
) {
  return {
    "@type": "CollectionPage",
    name,
    url,
    mainEntity: {
      "@type": "ItemList",
      numberOfItems: total,
      itemListElement: items.map((item, i) => ({
        "@type": "ListItem",
        position: i + 1,
        ...item,
      })),
    },
  };
}

export function Structured({ value }: { value: Record<string, unknown> }) {
  return (
    <script
      type="application/ld+json"
      dangerouslySetInnerHTML={{
        __html: JSON.stringify({
          "@context": "https://schema.org",
          ...value,
        }).replace(/</g, "\\u003c"),
      }}
    />
  );
}
