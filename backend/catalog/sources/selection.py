"""An explicit set of provider inventories, exact listings and shared feeds."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Selection:
    providers: frozenset[str] = frozenset()
    models: frozenset[tuple[str, str]] = frozenset()
    directory: bool = False
    references: bool = False
    # Providers on independent schedules (including paused ones) do not
    # participate in scheduled directory sweeps.
    independent: frozenset[str] = frozenset()

    @property
    def owners(self) -> frozenset[str]:
        return self.providers.union(provider for provider, _ in self.models)

    def entire(self, provider: str) -> bool:
        return provider in self.providers or (
            self.directory and provider not in self.independent
        )

    def listing(self, provider: str, upstream_id: str) -> bool:
        return self.entire(provider) or (provider, upstream_id) in self.models
