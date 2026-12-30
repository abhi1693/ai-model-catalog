import type { ComponentProps, ReactNode } from "react";
import { PageHeader } from "../organisms/page-header";

type Props = {
  header: ComponentProps<typeof PageHeader>;
  children: ReactNode;
  standalone?: boolean;
};

export function PageLayout({ header, children, standalone = false }: Props) {
  return (
    <>
      <PageHeader {...header} />
      <main className={standalone ? "wrap standalone" : "wrap"}>
        {children}
      </main>
    </>
  );
}
