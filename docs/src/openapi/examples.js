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
  cURL: (url) => {
    const [path, query] = url.split("?");
    if (!query) return { syntax: "bash", code: "curl -fsS '" + path + "'" };
    const lines = ["curl -fsS --get '" + path + "'"];
    for (const pair of query.split("&")) lines.push("  --data '" + pair + "'");
    return { syntax: "bash", code: lines.join(" \\\n") };
  },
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
  JavaScript: (url) => ({
    syntax: "javascript",
    code: [
      "const response = await fetch(" + JSON.stringify(url) + ");",
      "if (!response.ok) throw new Error(await response.text());",
      "console.log(await response.text());",
    ].join("\n"),
  }),
  Go: (url) => ({
    syntax: "go",
    code: [
      "package main",
      "",
      "import (",
      '    "io"',
      '    "log"',
      '    "net/http"',
      '    "os"',
      '    "time"',
      ")",
      "",
      "func main() {",
      "    client := &http.Client{Timeout: 30 * time.Second}",
      "    res, err := client.Get(" + JSON.stringify(url) + ")",
      "    if err != nil {",
      "        log.Fatal(err)",
      "    }",
      "    defer res.Body.Close()",
      "    if res.StatusCode != http.StatusOK {",
      "        log.Fatal(res.Status)",
      "    }",
      "    if _, err := io.Copy(os.Stdout, res.Body); err != nil {",
      "        log.Fatal(err)",
      "    }",
      "}",
    ].join("\n"),
  }),
  Java: (url) => ({
    syntax: "java",
    code: [
      "import java.net.URI;",
      "import java.net.http.*;",
      "import java.time.Duration;",
      "",
      "class Catalog {",
      "    public static void main(String[] args) throws Exception {",
      "        var request = HttpRequest.newBuilder()",
      "            .uri(URI.create(" + JSON.stringify(url) + "))",
      "            .timeout(Duration.ofSeconds(30))",
      "            .build();",
      "        var response = HttpClient.newHttpClient().send(",
      "            request, HttpResponse.BodyHandlers.ofString());",
      "        if (response.statusCode() != 200) {",
      "            throw new IllegalStateException(response.body());",
      "        }",
      "        System.out.println(response.body());",
      "    }",
      "}",
    ].join("\n"),
  }),
  "C#": (url) => ({
    syntax: "csharp",
    code: [
      "using System;",
      "using System.Net.Http;",
      "",
      "using var client = new HttpClient();",
      "var body = await client.GetStringAsync(" + JSON.stringify(url) + ");",
      "Console.WriteLine(body);",
    ].join("\n"),
  }),
  PHP: (url) => ({
    syntax: "php",
    code: [
      "<?php",
      "$body = file_get_contents('" + url + "');",
      "if ($body === false) {",
      "    throw new RuntimeException('Catalog request failed');",
      "}",
      "echo $body;",
    ].join("\n"),
  }),
  Ruby: (url) => ({
    syntax: "ruby",
    code: [
      "require 'net/http'",
      "",
      "url = URI('" + url + "')",
      "response = Net::HTTP.get_response(url)",
      "response.value",
      "puts response.body",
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
    requestUrl(origin, data).replaceAll("'", "%27"),
    !!data.responses?.["200"]?.content?.["application/rss+xml"],
  );
}
