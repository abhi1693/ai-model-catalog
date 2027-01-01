"""Generate the UI contract and browser tool descriptions from FastAPI."""

import argparse
import json
from pathlib import Path

from catalog.api import app
from catalog.api.terms import TERMS_URL

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
BROWSER_TOOLS = {
    "estimateCost": "estimate_cost",
    "listChanges": "list_changes",
    "searchModels": "search_models",
    "getModel": "get_model",
    "compareModels": "compare_models",
    "findReplacements": "find_replacements",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    spec = app.openapi()
    tools = {}
    for path in spec["paths"].values():
        operation = path["get"]
        key = operation["operationId"]
        if key not in BROWSER_TOOLS:
            continue
        params = operation["parameters"]
        tools[key] = {
            "name": BROWSER_TOOLS[key],
            "description": (
                f"{operation['description']} Personal use on wardnai.dev is free. "
                f"Commercial use requires a paid agreement ({TERMS_URL})."
            ),
            "inputSchema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {p["name"]: p["schema"] for p in params},
                "required": [p["name"] for p in params if p["required"]],
            },
        }
    if tools.keys() != BROWSER_TOOLS.keys():
        raise SystemExit("WebMCP tool refers to a missing operation")
    for name, body in (("openapi.json", spec), ("src/api/tools.json", tools)):
        target = FRONTEND / name
        content = json.dumps(body, indent=2, sort_keys=True) + "\n"
        if not args.check:
            target.write_text(content)
        elif not target.exists() or target.read_text() != content:
            raise SystemExit(f"Outdated {target}. Run python export_openapi.py.")


if __name__ == "__main__":
    main()
