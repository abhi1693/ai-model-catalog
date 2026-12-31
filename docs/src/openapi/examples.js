// Use the same encoded URL for copyable examples and the read-only console.
export function requestUrl(
  origin,
  { route, parameters, inputs },
  values = inputs,
) {
  const query = new URLSearchParams();
  let path = route;
  for (const field of parameters) {
    const value = values[field.name];
    if (field.in === "path") {
      path = path.replace("{" + field.name + "}", encodeURIComponent(value));
    } else if (field.in === "query") {
      for (const item of [value].flat()) {
        if (item != null && item !== "") query.append(field.name, item);
      }
    }
  }
  return origin + path + (query.size ? "?" + query : "");
}

export const clients = {
  cURL: (url) => ({ syntax: "bash", code: "curl -fsS '" + url + "'" }),
  Python: (url, rss) => ({
    syntax: "python",
    code: [
      ...(rss ? [] : ["import json"]),
      "from urllib.request import urlopen",
      "",
      "with urlopen(" + JSON.stringify(url) + ", timeout=30) as response:",
      rss
        ? '    print(response.read().decode("utf-8"))'
        : "    print(json.dumps(json.load(response), indent=2))",
    ].join("\n"),
  }),
  TypeScript: (url, rss) => ({
    syntax: "typescript",
    code: [
      "const response = await fetch(" + JSON.stringify(url) + ");",
      "if (!response.ok) throw new Error(await response.text());",
      rss
        ? "console.log(await response.text());"
        : "console.log(JSON.stringify(await response.json(), null, 2));",
    ].join("\n"),
  }),
};

export function example(language, data, origin) {
  return clients[language](
    requestUrl(origin, data),
    !!data.responses?.["200"]?.content?.["application/rss+xml"],
  );
}
