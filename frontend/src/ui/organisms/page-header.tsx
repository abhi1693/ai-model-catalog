import type { ReactNode } from "react";
import Link from "next/link";

type Props = {
  brand: ReactNode;
  navigation: { name: string; href: string }[];
  current: string;
  actions: ReactNode;
};

export function PageHeader({ brand, navigation, current, actions }: Props) {
  return (
    <header>
      <div className="wrap">
        <Link className="brand" href="/">
          {brand}
        </Link>
        <nav>
          {navigation.map(({ name, href }) => (
            <Link
              href={href}
              key={name}
              aria-current={current === name ? "page" : undefined}
            >
              {name}
            </Link>
          ))}
        </nav>
        <div className="links">{actions}</div>
      </div>
    </header>
  );
}
