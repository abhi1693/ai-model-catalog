import React from "react";
import CodeBlock from "@theme/CodeBlock";
import { useCatalog } from "./server";

export default function ServerCode({ children, ...props }) {
  const { origin } = useCatalog();
  return (
    <CodeBlock {...props}>{children.replaceAll("{server}", origin)}</CodeBlock>
  );
}
