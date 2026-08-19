"""Canonical team fingerprints.

The implementation lives in `champions_api.services.fingerprint` and is
re-exported here.

Both sides need it: the ingestion pipeline computes the fingerprints, and the
API reads `loadout_fingerprint` to find a published list that can lend a stat
spread. Dependencies run scraper -> backend and never the reverse, so the
shared logic sits in the backend and the API stays deployable without shipping
the ingestion code alongside it.
"""

from champions_api.services.fingerprint import (  # noqa: F401
    build_fingerprint,
    loadout_fingerprint,
    slot_signature,
    species_fingerprint,
)

__all__ = [
    "build_fingerprint",
    "loadout_fingerprint",
    "slot_signature",
    "species_fingerprint",
]
