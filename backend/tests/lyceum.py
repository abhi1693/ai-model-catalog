"""Synthetic tariffs with separate dollar and euro books."""

PRICES = """{
  "off_peak": {
    "hours":"22:00 to 06:00 CET, which is 1 PM to 9 PM Pacific, 4 PM to midnight Eastern",
    "discount":"50% off input, cached input and output",
    "how":"The off-peak price applies automatically to every account."
  },
  "models_per_million_tokens":[
    {"id":"deepseek/deepseek-v4.1-flash","name":"DeepSeek V4.1 Flash",
     "context":"1M","usd":{"input":0.33,"cached":0.033,"output":1.3},"off_peak":null},
    {"id":"deepseek/deepseek-v4.1-flash-1214","name":"DeepSeek V4.1 Flash 1214",
     "usd":{"input":0.33,"cached":0.033,"output":1.3},
     "eur":{"input":0.30,"cached":0.03,"output":1.2},
     "off_peak":{"usd":{"input":0.165,"cached":0.0165,"output":0.65}}},
    {"id":"deepseek/deepseek-v4-flash-0731","name":"DeepSeek V4 Flash",
     "usd":{"input":0.25,"cached":0.06,"output":0.3},
     "off_peak":{"usd":{"input":0.125,"cached":0.03,"output":0.15}}},
    {"id":"qwen/qwen3-embedding-8b","name":"Qwen3 Embedding",
     "usd":{"input":0.02,"cached":0.02,"output":0},"off_peak":null,
     "note":"Billed on input only."},
    {"id":"cloudflare/clef","name":"Clef",
     "usd":{"input":0.24,"cached":0.24,"output":0},"off_peak":null,
     "note":"Decision model: it answers with probabilities. Billed on input only."},
    {"id":"lyceum/router","name":"Lyceum Router","billed_as":"z-ai/glm-5.3-flash",
     "usd":{"input":0.2,"cached":0.05,"output":0.5},"off_peak":null},
    {"id":"qwen/qwen3.8-27b-instant","name":"Qwen3.8 Instant",
     "billed_as":"qwen/qwen3.8-27b","usd":{"input":0.4,"cached":0.1,"output":2.4},"off_peak":null}
  ],
  "gpus_per_gpu_hour":[{"id":"b200","onDemand":{"USD":9.99}}]
}"""

RETIREMENTS = """
## Current status

| Model | Model ID | Retires on | Use instead |
| - | - | - | - |
| DeepSeek V4 Flash | `deepseek/deepseek-v4-flash-0731` | 5 January 2099 | `deepseek/deepseek-v4.1-flash` |
"""
