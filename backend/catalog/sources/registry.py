"""Register fixed sources here. The refresh service has no provider imports."""

import re
from dataclasses import dataclass, replace
from functools import partial
from urllib.parse import urlsplit

from ..schemas.catalog import Source, SourceOrigin
from . import (
    aimlapi,
    assemblyai_gateway,
    azure,
    bedrock,
    cerebras,
    chutes,
    coralbricks,
    deepinfra,
    genai_prices,
    huggingface,
    inferenceapis,
    litellm,
    llm_prices,
    llmgateway,
    lyceum,
    morph,
    nanogpt,
    nearai,
    nebius,
    neuralwatt,
    openinfer,
    openrouter,
    openrouter_video,
    ovhcloud,
    polly,
    portkey,
    prime,
    sambanova,
    vercel,
)
from .documents import (
    abliteration,
    anthropic as claude_prices,
    assemblyai,
    deepseek,
    fireworks,
    gemini as gemini_prices,
    groq,
    meta,
    minimax,
    mistral,
    mistral_prices,
    moonshotai,
    morph_speech,
    openai as openai_prices,
    orchestrator,
    perplexity,
    subq,
    together,
    voyage,
    workers_ai,
    xai,
    xiaomi,
    zai,
)
from .feeds import ComparisonFeed, DirectoryLoader, NoticeFeed, ProviderFeed, RateFeed
from .models_dev import source as models_dev
from .models_dev.endpoints import CATALOG, LABS, STABLE
from .notices import (
    anthropic,
    gemini,
    groq as groq_notices,
    lyceum as lyceum_notices,
    openai,
    together as together_notices,
)
from .selection import Selection


@dataclass(frozen=True)
class SourceRegistry:
    providers: tuple[ProviderFeed, ...] = ()
    directories: tuple[DirectoryLoader, ...] = ()
    notices: tuple[NoticeFeed, ...] = ()
    regions: tuple[ProviderFeed, ...] = ()
    supplements: tuple[RateFeed, ...] = ()
    comparisons: tuple[ComparisonFeed, ...] = ()
    provider_order: tuple[str, ...] = ()

    @property
    def provider_ids(self) -> frozenset[str]:
        return frozenset(
            feed.provider
            for feed in self.providers
            if not feed.pricing_only and not feed.inventory_only
        )

    @property
    def official_feeds(self) -> tuple[ProviderFeed | NoticeFeed | RateFeed, ...]:
        return (
            *self.providers,
            *self.notices,
            *self.regions,
            *self.supplements,
        )

    @property
    def owners(self) -> frozenset[str]:
        return frozenset(f.provider for f in self.official_feeds)

    def selected(self, scope: Selection) -> "SourceRegistry":
        owners = scope.owners
        return replace(
            self,
            providers=tuple(f for f in self.providers if f.provider in owners),
            regions=tuple(f for f in self.regions if f.provider in owners),
            supplements=tuple(f for f in self.supplements if f.provider in owners),
            notices=tuple(f for f in self.notices if f.provider in owners),
            directories=(
                tuple(
                    (
                        partial(models_dev.fetch, selection=scope)
                        if load is models_dev.fetch
                        else load
                    )
                    for load in self.directories
                )
                if scope.directory or owners
                else ()
            ),
        )

    def __post_init__(self) -> None:
        if len(self.providers) != len({f.provider for f in self.providers}) or len(
            self.notices
        ) != len({feed.provider for feed in self.notices}):
            raise ValueError("A provider can have one direct feed and one notice feed")
        names: set[str] = set()
        feeds: tuple[ProviderFeed | NoticeFeed | ComparisonFeed | RateFeed, ...] = (
            *self.official_feeds,
            *self.comparisons,
        )
        for feed in feeds:
            if not isinstance(feed, ComparisonFeed) and not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._-]*", feed.provider
            ):
                raise ValueError("Invalid provider ID")
            if (
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*", feed.name)
                or feed.name.casefold() in names
            ):
                raise ValueError("Source names must be distinct and valid")
            names.add(feed.name.casefold())
            urls = [feed.url]
            if isinstance(feed, (NoticeFeed, ProviderFeed)) and feed.document_url:
                urls.append(feed.document_url)
            if isinstance(feed, ProviderFeed) and feed.query:
                urls.append(feed.query.url)
            for url in urls:
                address = urlsplit(url)
                if (
                    address.scheme != "https"
                    or not address.hostname
                    or address.username is not None
                ):
                    raise ValueError(
                        "Sources must use fixed HTTPS URLs without credentials"
                    )


DEFAULT_SOURCES = SourceRegistry(
    providers=(
        abliteration.feed,
        aimlapi.feed,
        assemblyai.feed,
        assemblyai_gateway.feed,
        azure.feed,
        cerebras.feed,
        openrouter.feed,
        chutes.feed,
        coralbricks.feed,
        deepinfra.feed,
        polly.feed,
        prime.feed,
        sambanova.feed,
        vercel.feed,
        huggingface.feed,
        inferenceapis.feed,
        llmgateway.feed,
        lyceum.feed,
        morph.feed,
        ovhcloud.feed,
        nanogpt.feed,
        nearai.feed,
        nebius.feed,
        neuralwatt.feed,
        openinfer.feed,
        openai_prices.feed,
        deepseek.feed,
        fireworks.feed,
        gemini_prices.feed,
        claude_prices.feed,
        subq.feed,
        together.feed,
        groq.feed,
        meta.feed,
        minimax.feed,
        mistral.feed,
        moonshotai.feed,
        orchestrator.feed,
        perplexity.feed,
        voyage.feed,
        workers_ai.feed,
        xiaomi.feed,
        xai.feed,
        zai.feed,
    ),
    directories=(models_dev.fetch,),
    supplements=(
        mistral_prices.feed,
        morph_speech.feed,
        openrouter_video.feed,
        ovhcloud.pricing,
    ),
    comparisons=(litellm.feed, genai_prices.feed, llm_prices.feed, *portkey.feeds),
    regions=bedrock.feeds,
    notices=(
        openai.feed,
        anthropic.feed,
        gemini.feed,
        groq_notices.feed,
        lyceum_notices.feed,
        together_notices.feed,
    ),
    provider_order=("cerebras", "openai", "anthropic", "gemini", "fireworks"),
)


# Archived observations keep the price URL even when the listing came from a directory.
HISTORY_NORMALIZERS = {
    feed.url: feed.normalize_history
    for feed in DEFAULT_SOURCES.providers
    if feed.normalize_history is not None
}

OFFICIAL_PROVIDERS = {
    feed.url: feed.provider for feed in DEFAULT_SOURCES.official_feeds
}
THIRD_PARTY = frozenset(
    (CATALOG, STABLE, LABS, *(feed.url for feed in DEFAULT_SOURCES.comparisons))
)


def source_origin(url: str | None, provider: str | None) -> SourceOrigin | None:
    """Match the entire registered URL before shortening it for display."""
    if url in THIRD_PARTY:
        return "third_party"
    if url and provider and OFFICIAL_PROVIDERS.get(url) == provider:
        return "official"
    return None


def public_sources(sources: list[Source]) -> list[Source]:
    """Expose provenance on reads without changing receipts or stored snapshots."""
    result = []
    for source in sources:
        owner = OFFICIAL_PROVIDERS.get(source.url)
        result.append(
            source.model_copy(
                update={"provider": owner, "origin": source_origin(source.url, owner)}
            )
        )
    return result
