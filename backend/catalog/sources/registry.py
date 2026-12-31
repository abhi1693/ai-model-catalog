"""Register fixed sources here. The refresh service has no provider imports."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from . import (
    bedrock,
    cerebras,
    deepinfra,
    genai_prices,
    huggingface,
    litellm,
    llm_prices,
    openrouter,
    openrouter_video,
    portkey,
    vercel,
)
from .documents import (
    anthropic as claude_prices,
    deepseek,
    gemini as gemini_prices,
    groq,
    mistral,
    mistral_prices,
    openai as openai_prices,
    together,
    xai,
)
from .feeds import ComparisonFeed, DirectoryLoader, NoticeFeed, ProviderFeed, RateFeed
from .models_dev import source as models_dev
from .notices import (
    anthropic,
    gemini,
    groq as groq_notices,
    openai,
    together as together_notices,
)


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

    def __post_init__(self) -> None:
        if len(self.providers) != len({f.provider for f in self.providers}) or len(
            self.notices
        ) != len({feed.provider for feed in self.notices}):
            raise ValueError("A provider can have one direct feed and one notice feed")
        names: set[str] = set()
        feeds: tuple[ProviderFeed | NoticeFeed | ComparisonFeed | RateFeed, ...] = (
            *self.providers,
            *self.notices,
            *self.comparisons,
            *self.supplements,
            *self.regions,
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
                raise ValueError("Source names must be distinct safe filenames")
            names.add(feed.name.casefold())
            urls = [feed.url]
            if isinstance(feed, NoticeFeed) and feed.document_url:
                urls.append(feed.document_url)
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
        cerebras.feed,
        openrouter.feed,
        deepinfra.feed,
        vercel.feed,
        huggingface.feed,
        openai_prices.feed,
        deepseek.feed,
        gemini_prices.feed,
        claude_prices.feed,
        together.feed,
        groq.feed,
        mistral.feed,
        xai.feed,
    ),
    directories=(models_dev.fetch,),
    supplements=(mistral_prices.feed, openrouter_video.feed),
    comparisons=(litellm.feed, genai_prices.feed, llm_prices.feed, *portkey.feeds),
    regions=bedrock.feeds,
    notices=(
        openai.feed,
        anthropic.feed,
        gemini.feed,
        groq_notices.feed,
        together_notices.feed,
    ),
    provider_order=("cerebras", "openai", "anthropic", "gemini", "fireworks"),
)
