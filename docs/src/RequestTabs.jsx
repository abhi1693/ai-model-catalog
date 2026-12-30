import React from "react";
import Tabs from "@theme/Tabs";
import TabItem from "@theme/TabItem";
import CodeBlock from "@theme/CodeBlock";
import { clients, example } from "./openapi/examples";
import { useCatalog } from "./server";
import model from "@site/content/operations/getModel.json";

export default function RequestTabs() {
  const { origin } = useCatalog();
  return (
    <Tabs groupId="client">
      {Object.keys(clients).map((name) => {
        const { code, syntax } = example(name, model, origin);
        return (
          <TabItem key={name} value={name} label={name}>
            <CodeBlock language={syntax}>{code}</CodeBlock>
          </TabItem>
        );
      })}
    </Tabs>
  );
}
