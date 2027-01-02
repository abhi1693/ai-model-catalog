"""Exact Bedrock Runtime IDs, AWS usage stems and supported service tiers."""

from collections.abc import Iterator
from dataclasses import dataclass

GEO = {
    "us-east-1": "us",
    "us-west-2": "us",
    "eu-central-1": "eu",
    "eu-west-1": "eu",
    "ap-south-1": "apac",
    "ap-southeast-1": "apac",
}
PRO = "amazon.nova-pro-v1:0"
LITE = "amazon.nova-lite-v1:0"
MICRO = "amazon.nova-micro-v1:0"
LITE2 = "amazon.nova-2-lite-v1:0"
INPUT = "input-tokens"
OUTPUT = "output-tokens"
READ = "cache-read-input-token-count"
WRITE = "cache-write-input-token-count"


@dataclass(frozen=True)
class Profile:
    model_id: str
    stem: str
    services: tuple[str, ...]
    nova_cache: bool = False

    def meters(self) -> Iterator[tuple[str, str, str]]:
        # Batch follows the global suffix. Flex and Priority precede it.
        scope = "-cross-region-global" if self.model_id.startswith("global.") else ""
        for service in self.services:
            mode = "" if service == "standard" else "-" + service
            suffix = scope + mode if service == "batch" else mode + scope
            fields = (
                (INPUT, OUTPUT)
                if not self.nova_cache or service in ("batch", "latency-optimized")
                else (INPUT, OUTPUT, READ, WRITE)
            )
            for field in fields:
                yield service, field, f"{self.stem}-{field}{suffix}"


def nova_profiles(region: str) -> Iterator[Profile]:
    # The AWS model cards identify the profile IDs and their source regions.
    # Geographic inference uses the calling region's ordinary on-demand meters.
    geo = GEO[region]
    standard = ("standard", "batch")
    tiers = (*standard, "flex", "priority")
    if region == "us-east-1":
        yield Profile(MICRO, "NovaMicro", standard, nova_cache=True)
        yield Profile(LITE, "NovaLite", standard, nova_cache=True)
        yield Profile(PRO, "NovaPro", tiers, nova_cache=True)
    elif region == "us-west-2":
        yield Profile(LITE, "NovaLite", ("standard",), nova_cache=True)
    yield Profile(f"{geo}.{LITE}", "NovaLite", standard, nova_cache=True)
    pro = (*tiers, "latency-optimized") if geo == "us" else tiers
    yield Profile(f"{geo}.{PRO}", "NovaPro", pro, nova_cache=True)
    if geo in ("us", "eu"):
        yield Profile(f"{geo}.{MICRO}", "NovaMicro", standard, nova_cache=True)
        yield Profile(f"{geo}.{LITE2}", "Nova2.0Lite", tiers, nova_cache=True)
    yield Profile(f"global.{LITE2}", "Nova2.0Lite", tiers, nova_cache=True)


# The model cards list in-region inference, Priority and Flex separately.
# A priced Batch SKU alone does not imply that the region accepts Batch jobs.
# https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html
# https://docs.aws.amazon.com/bedrock/latest/userguide/batch-inference-supported.html
EAST = "us-east-1"
WEST = "us-west-2"
MUMBAI = "ap-south-1"
US_INDIA = frozenset({EAST, WEST, MUMBAI})
US_APAC = US_INDIA | {"ap-southeast-1"}
WITH_IRELAND = US_INDIA | {"eu-west-1"}
WITH_FRANKFURT = WITH_IRELAND | {"eu-central-1"}
WEST_INDIA = frozenset({WEST, MUMBAI})


@dataclass(frozen=True)
class RuntimeModel:
    model_id: str
    stem: str | None = None
    regions: frozenset[str] = frozenset(GEO)
    batch: frozenset[str] = frozenset()
    priority_and_flex: bool = True

    def services(self, region: str) -> tuple[str, ...]:
        enabled = ("standard", "batch") if region in self.batch else ("standard",)
        return (*enabled, "flex", "priority") if self.priority_and_flex else enabled


# Where the Price List uses a different spelling, keep the exact stem. The
# corresponding Mantle ID is not necessarily the Runtime ID.
MODELS = (
    RuntimeModel(
        "deepseek.v3-v1:0",
        "DeepSeek-V3.1",
        US_APAC,
        WEST_INDIA,
        priority_and_flex=False,
    ),
    RuntimeModel("deepseek.v3.2", regions=US_APAC, batch=US_INDIA),
    RuntimeModel("google.gemma-3-4b-it", "Gemma-3-4B-IT", batch=WITH_IRELAND),
    RuntimeModel("google.gemma-3-12b-it", "Gemma-3-12B-IT", batch=WITH_IRELAND),
    RuntimeModel("google.gemma-3-27b-it", "Gemma-3-27B-IT", batch=WITH_IRELAND),
    RuntimeModel("minimax.minimax-m2", "Minimax-M2", batch=WITH_IRELAND),
    RuntimeModel("minimax.minimax-m2.1", batch=WITH_FRANKFURT),
    RuntimeModel("minimax.minimax-m2.5"),
    RuntimeModel("mistral.devstral-2-123b", batch=WITH_FRANKFURT),
    RuntimeModel(
        "mistral.magistral-small-2509", "Magistral-Small-2509", batch=US_INDIA
    ),
    RuntimeModel(
        "mistral.ministral-3-3b-instruct", "Ministral-3-3b-Instruct", batch=US_INDIA
    ),
    RuntimeModel(
        "mistral.ministral-3-8b-instruct", "Ministral-3-8b-Instruct", batch=WITH_IRELAND
    ),
    RuntimeModel(
        "mistral.ministral-3-14b-instruct",
        "Ministral-3-14b-Instruct",
        batch=WITH_IRELAND,
    ),
    RuntimeModel(
        "mistral.mistral-large-3-675b-instruct",
        "Mistral-Large-3-675b-Instruct",
        US_INDIA,
        US_INDIA,
    ),
    RuntimeModel(
        "mistral.voxtral-mini-3b-2507", "Voxtral-Mini-3B-2507", batch=WITH_IRELAND
    ),
    RuntimeModel("moonshot.kimi-k2-thinking", "Kimi-K2-Thinking", US_APAC, US_INDIA),
    RuntimeModel("moonshotai.kimi-k2.5", regions=US_APAC, batch=US_INDIA),
    RuntimeModel(
        "nvidia.nemotron-nano-3-30b", "Nemotron-Nano-3-30B", batch=WITH_IRELAND
    ),
    RuntimeModel(
        "nvidia.nemotron-nano-9b-v2", "Nemotron-Nano-9B-V2", batch=WITH_IRELAND
    ),
    RuntimeModel(
        "nvidia.nemotron-nano-12b-v2",
        "Nemotron-Nano-12B-V2-VL-BF16",
        batch=WITH_IRELAND,
    ),
    RuntimeModel("nvidia.nemotron-super-3-120b"),
    RuntimeModel("openai.gpt-oss-20b-1:0", "gpt-oss-20b", batch=WITH_FRANKFURT),
    RuntimeModel("openai.gpt-oss-120b-1:0", "gpt-oss-120b", batch=WITH_FRANKFURT),
    RuntimeModel(
        "openai.gpt-oss-safeguard-20b", "GPT-OSS-Safeguard-20B", batch=WITH_IRELAND
    ),
    RuntimeModel(
        "openai.gpt-oss-safeguard-120b", "GPT-OSS-Safeguard-120B", batch=WITH_IRELAND
    ),
    RuntimeModel("qwen.qwen3-32b-v1:0", "Qwen3-32B", batch=WITH_FRANKFURT),
    RuntimeModel(
        "qwen.qwen3-235b-a22b-2507-v1:0",
        "Qwen3-235B-A22B",
        batch=WEST_INDIA | {"eu-central-1"},
    ),
    RuntimeModel(
        "qwen.qwen3-coder-30b-a3b-v1:0", "Qwen3Coder-30B-A3B", batch=WITH_FRANKFURT
    ),
    RuntimeModel(
        "qwen.qwen3-coder-480b-a35b-v1:0", "Qwen3Coder-480B-A35B", US_APAC, WEST_INDIA
    ),
    RuntimeModel(
        "qwen.qwen3-coder-next", batch=frozenset({EAST}), priority_and_flex=False
    ),
    # The alternate Qwen3Next stem has no standard pair in the price lists.
    RuntimeModel("qwen.qwen3-next-80b-a3b", "qwen3-next-80b-a3b", batch=WITH_IRELAND),
    RuntimeModel("qwen.qwen3-vl-235b-a22b", "Qwen3-VL-235B-A22B", batch=WITH_IRELAND),
    RuntimeModel("writer.palmyra-vision-7b"),
    RuntimeModel("zai.glm-4.7", regions=US_APAC, batch=US_INDIA),
    RuntimeModel("zai.glm-4.7-flash", batch=WITH_FRANKFURT),
)


def profiles(region: str) -> Iterator[Profile]:
    yield from nova_profiles(region)
    for model in MODELS:
        if region in model.regions:
            yield Profile(
                model.model_id, model.stem or model.model_id, model.services(region)
            )
