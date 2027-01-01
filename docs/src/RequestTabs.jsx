import React, { useId } from "react";
import CodeBlock from "@theme/CodeBlock";
import ChoiceMenu from "./openapi/ChoiceMenu";
import { clients, example } from "./openapi/examples";
import { useCatalog } from "./server";
import useOption from "./useOption";
import model from "@site/content/operations/getModel.json";
import "./request-tabs.css";

const languages = Object.keys(clients);
const common = ["cURL", "Python", "TypeScript"];
const more = languages.filter((name) => !common.includes(name));

export default function RequestTabs() {
  const { origin } = useCatalog();
  const id = useId();
  const [language, select] = useOption("language", languages, "cURL");
  const visible = common.includes(language) ? common : [...common, language];

  function navigate(event, index) {
    const count = visible.length;
    const next = {
      ArrowRight: (index + 1) % count,
      ArrowLeft: (index + count - 1) % count,
      Home: 0,
      End: count - 1,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    event.currentTarget.parentElement.children[next].focus();
    select(visible[next]);
  }

  return (
    <div className="guide-request">
      <div className="guide-toolbar">
        <div role="tablist" aria-label="Request language">
          {visible.map((name, index) => (
            <button
              type="button"
              key={name}
              role="tab"
              id={id + "-tab-" + index}
              aria-selected={language === name}
              aria-controls={id + "-example-" + index}
              tabIndex={language === name ? 0 : -1}
              onKeyDown={(event) => navigate(event, index)}
              onClick={() => select(name)}
            >
              {name}
            </button>
          ))}
        </div>
        <div className="guide-more">
          <ChoiceMenu
            id="guide-more"
            label="More languages"
            caption="More"
            value={language}
            options={more}
            onChange={select}
          />
        </div>
        <div className="guide-language">
          <ChoiceMenu
            id="guide-language"
            label="Request language"
            value={language}
            options={languages}
            onChange={select}
          />
        </div>
      </div>
      {visible.map((name, index) => {
        const { code, syntax } = example(name, model, origin);
        return (
          <div
            key={name}
            role="tabpanel"
            hidden={language !== name}
            id={id + "-example-" + index}
            aria-labelledby={id + "-tab-" + index}
          >
            <CodeBlock language={syntax}>{code}</CodeBlock>
          </div>
        );
      })}
    </div>
  );
}
