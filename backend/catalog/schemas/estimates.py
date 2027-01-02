"""Disjoint billable quantities for a single request or identical requests."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from .base import Record, bounds
from .catalog import Source
from .pricing import Amount, Condition, PriceValidity

Count = Annotated[int, bounds(0, 1_000_000_000_000)]
Measure = Annotated[float, bounds(0, 1_000_000_000), Field(allow_inf_nan=False)]
Choice = Annotated[str, Field(max_length=96)]


class Workload(Record):
    at: AwareDatetime | None = Field(
        default=None, description="Execution instant with time zone. Defaults to now."
    )
    input_tokens: Count = Field(
        default=0, description="Uncached text tokens, excluding cache writes."
    )
    output_tokens: Count = Field(
        default=0, description="Text tokens, excluding separately counted reasoning."
    )
    reasoning_tokens: Count = 0
    cache_read_tokens: Count = 0
    cache_write_tokens: Count = 0
    cache_ttl: Choice | None = None
    explicit_cache: bool = False
    storage_token_hours: Count = 0
    audio_input_tokens: Count = 0
    audio_output_tokens: Count = 0
    audio_cached_tokens: Count = 0
    image_input_tokens: Count = 0
    image_cached_tokens: Count = 0
    image_output_tokens: Count = 0
    input_characters: Count = 0
    output_characters: Count = 0
    pages: Count = Field(default=0, description="Document pages processed per request.")
    input_images: Count = 0
    images: Count = 0
    megapixels: Measure = 0
    output_tiles: Count = Field(
        default=0,
        description="Billable 512 × 512 output tiles per image request, before multiplying by steps.",
    )
    input_tiles: Count = Field(
        default=0,
        description="Billable 512 × 512 tiles across all input images per request, before multiplying by steps.",
    )
    diffusion_steps: Count = Field(
        default=0,
        description="Billable diffusion steps per image request. Required with tile pricing.",
    )
    audio_input_seconds: Measure = 0
    audio_output_seconds: Measure = 0
    video_input_tokens: Count = 0
    video_output_tokens: Count = 0
    input_megapixels: Measure = 0
    video_input_seconds: Measure = 0
    video_seconds: Measure = 0
    video_megapixel_seconds: Measure = Field(
        default=0,
        description="Billable output megapixels multiplied by video duration in seconds, per generation.",
    )
    video_tokens: Count = Field(
        default=0,
        description="Total billable video tokens after provider duration minimums, including input when applicable.",
    )
    session_seconds: Measure = Field(
        default=0,
        description="Session seconds, excluding separately billed video and standby intervals.",
    )
    video_session_seconds: Measure = 0
    standby_seconds: Measure = 0
    protocol: Choice = "default"
    client_messages: Count = 0
    streaming: bool = False
    multilingual: bool = False
    diarize: bool = False
    keyterm: bool = False
    redact: bool = False
    detect_entities: bool = False
    searches: Count = 0
    maps_searches: Count = 0
    searches_used: Count | None = Field(
        default=None,
        description="Prior queries this month across the shared allowance.",
    )
    maps_searches_used: Count | None = Field(
        default=None, description="Prior Maps queries this month."
    )
    grounded_prompts: Count = 0
    grounded_prompts_used: Count | None = Field(
        default=None,
        description="Prior grounded prompts today across the shared daily allowance.",
    )
    maps_grounded_prompts: Count = 0
    maps_grounded_prompts_used: Count | None = Field(
        default=None, description="Prior Maps grounded prompts today."
    )
    search_units: Count = 0
    tool_calls: Count = 0
    requests: Annotated[int, bounds(1, 1_000_000)] = Field(
        default=1,
        description="Number of identical requests. For per-song pricing, count one request per song. All other quantities are per request.",
    )
    context_tokens: Count | None = Field(
        default=None,
        description="Provider-reported total prompt size when media contribute tokens.",
    )
    region: Choice = "global"
    route: Choice | None = None
    service_tier: Choice = "standard"
    completion_window: Choice = "soonest"
    batch: bool = False
    resolution: Choice | None = None
    input_resolution: Choice | None = None
    quality: Choice | None = None
    style: Choice | None = None
    mode: Choice | None = None
    generate_audio: bool | None = None
    input_video: bool | None = None
    thinking: bool | None = None
    voice_control: bool | None = None
    speaker_labels: bool | None = None
    websocket: bool | None = None
    domain: Choice | None = None
    search_context_size: Choice | None = None
    keyterms_prompt: Count | None = None

    @property
    def counted_tokens(self) -> int:
        """Prompt tokens explicitly reported across modalities and caches."""
        return (
            self.input_tokens
            + self.cache_read_tokens
            + self.cache_write_tokens
            + self.audio_input_tokens
            + self.audio_cached_tokens
            + self.video_input_tokens
            + self.image_input_tokens
            + self.image_cached_tokens
        )

    @property
    def prompt_size(self) -> int:
        return (
            self.context_tokens
            if self.context_tokens is not None
            else self.counted_tokens
        )


class EstimateRequest(Workload):
    provider: Choice
    upstream_id: str = Field(max_length=512)


class Charge(Record):
    component: str
    units: Amount
    unit: str
    quantity: int
    price: Amount
    cost: Amount
    source: str


class Estimate(PriceValidity):
    provider: str
    upstream_id: str
    at: datetime
    currency: Literal["USD"] = "USD"
    lines: list[Charge]
    applied: list[Condition]
    warnings: list[str]
    subtotal: Amount
    total: Amount | None
    sources: list[Source]
