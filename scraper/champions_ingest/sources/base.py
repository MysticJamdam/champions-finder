"""Source interface.

Adding a data source means adding one file in this package. It must expose a
`Source` subclass; the registry finds it, the pipeline does the rest.
"""

from __future__ import annotations

import abc
from collections.abc import Iterator

from ..core.models import NormalizedTeam


class Source(abc.ABC):
    #: stable identifier, stored on every team row
    key: str
    #: human-readable name shown in the UI
    name: str
    #: where the data came from
    url: str | None = None
    #: licensing / terms note. Required reading before enabling an HTTP source.
    license_note: str | None = None
    #: whether the site's terms and robots.txt permit automated access
    automated_access_allowed: bool = False
    #: sample data that must never be mistaken for real ingestion
    is_sample: bool = False
    #: sources are opt-in; the CLI refuses to run a disabled one
    enabled: bool = True

    @abc.abstractmethod
    def fetch(self, format_key: str) -> Iterator[NormalizedTeam]:
        """Yield normalized teams. Raise nothing for individual bad records —
        yield what parses and let the pipeline report the rest."""


class HttpSource(Source):
    """Base for sources that hit a remote site.

    Subclasses must set `automated_access_allowed = True` and a `license_note`
    explaining why, and must fetch through `self.client` so robots.txt and rate
    limiting are actually enforced.
    """

    automated_access_allowed = False
    #: Floor between requests to one host. robots.txt `Crawl-delay` raises it
    #: per host, and an advertised `RateLimit` budget overrides it adaptively,
    #: so this only needs to be a sane minimum rather than a worst case.
    request_delay_seconds: float = 1.0
    #: How many requests to one host may overlap. Keep it in the range a
    #: browser would use; this is bulk ingestion, not a load test.
    max_workers: int = 1

    def __init__(self):
        from ..core.polite import PoliteClient

        if not self.automated_access_allowed:
            raise RuntimeError(
                f"Source '{self.key}' has not declared automated access as permitted. "
                "Check the site's robots.txt and terms of service, then set "
                "automated_access_allowed=True with a license_note explaining why."
            )
        self.client = PoliteClient(
            delay_seconds=self.request_delay_seconds, max_workers=self.max_workers
        )
