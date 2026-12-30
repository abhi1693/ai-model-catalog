"""Fixed upstream endpoints, provider aliases and opt-in subscription catalogs."""

STABLE = "https://models.dev/api.json"
ALIASES = {"google": "gemini", "fireworks-ai": "fireworks", "togetherai": "together"}

BASE = "https://models.dev/experimental/v2.0"
PLANS = ("openai-codex", "openai-chatgpt", "google-ai-plan")
INCLUDE = "?include=" + ",".join(PLANS)
CATALOG = BASE + "/api.json"
INDEX = BASE + "/index.json"
LABS = "https://models.dev/models.json?type=all"
