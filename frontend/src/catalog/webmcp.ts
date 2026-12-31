import {
  compareModels,
  estimateCost,
  listChanges,
  findReplacements,
  getModel,
  searchModels,
} from "../api/catalog";
import { ApiError } from "../api/request";
import definitions from "../api/tools.json";

type Operation = keyof typeof definitions;
type BrowserTool = (typeof tools)[number];

// WebMCP is optional. Its platform interfaces are not in TypeScript's DOM lib yet.
interface ModelContext {
  registerTool(
    tool: BrowserTool,
    options: { signal: AbortSignal },
  ): Promise<void> | void;
  waitForToolsUntil?(ready: Promise<unknown>): void;
}

declare global {
  interface Document {
    readonly modelContext?: ModelContext;
  }
  interface Navigator {
    readonly modelContext?: ModelContext;
  }
}

function browserTool<P>(
  operation: Operation,
  lookup: (params: P) => Promise<unknown>,
) {
  return {
    ...definitions[operation],
    annotations: { readOnlyHint: true, untrustedContentHint: true },
    async execute(params: P) {
      try {
        return await lookup(params);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404)
          throw new Error(
            "Unknown model. Use search_models to find exact provider and upstream IDs.",
          );
        if (error instanceof ApiError && error.status === 422)
          throw new Error(
            "Invalid input. Check the tool's parameter types and limits.",
          );
        throw new Error("Catalog unavailable. Retry the lookup later.");
      }
    },
  };
}

const tools = [
  browserTool("searchModels", searchModels),
  browserTool("getModel", getModel),
  browserTool("compareModels", compareModels),
  browserTool("estimateCost", estimateCost),
  browserTool("listChanges", listChanges),
  browserTool("findReplacements", findReplacements),
];

export function registerCatalogTools() {
  const context = document.modelContext ?? navigator.modelContext;
  if (!context?.registerTool) return;
  const controller = new AbortController();
  const ready = Promise.allSettled(
    tools.map(async (tool) => {
      await context.registerTool(tool, { signal: controller.signal });
    }),
  );
  context.waitForToolsUntil?.(ready);
  return () => controller.abort();
}
