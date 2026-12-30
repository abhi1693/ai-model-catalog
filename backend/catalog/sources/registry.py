"""Register fixed sources here. The refresh service has no provider imports."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from . import cerebras, openrouter
from .feeds import DirectoryLoader, NoticeFeed, ProviderFeed
from .models_dev import source as models_dev
from .notices import anthropic, gemini, openai


@dataclass(frozen=True)
class SourceRegistry:
    providers: tuple[ProviderFeed, ...] = ()
    directories: tuple[DirectoryLoader, ...] = ()
    notices: tuple[NoticeFeed, ...] = ()
    provider_order: tuple[str, ...] = ()

    @property
    def provider_ids(self) -> frozenset[str]:
        return frozenset(feed.provider for feed in self.providers)

    def __post_init__(self) -> None:
        if len(self.providers) != len(self.provider_ids) or len(self.notices) != len(
            {feed.provider for feed in self.notices}
        ):
            raise ValueError("A provider can have one direct feed and one notice feed")
        names: set[str] = set()
        feeds: tuple[ProviderFeed | NoticeFeed, ...] = (*self.providers, *self.notices)
        for feed in feeds:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", feed.provider):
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
    providers=(cerebras.feed, openrouter.feed),
    directories=(models_dev.fetch,),
    notices=(openai.feed, anthropic.feed, gemini.feed),
    provider_order=("cerebras", "openai", "anthropic", "gemini", "fireworks"),
)
