"""The contract every source must produce.

A source's only job is to emit `NormalizedTeam` objects. Everything downstream
(normalization, dedup, DB writes) is shared, so adding a source means adding one
file under sources/ and nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# Champions stat keys. Note there is no IV counterpart: Champions has no IVs.
STAT_KEYS = ("hp", "atk", "def", "spa", "spd", "spe")

# Regulation M-B stat point limits (see shared/data/formats/reg-mb.json).
SP_PER_STAT_MAX = 32
SP_TOTAL_MAX = 66
# Published conversion from the legacy EV system, used when a source exports
# Showdown-style EV lines instead of Champions stat points.
EVS_PER_SP = 8


@dataclass
class NormalizedMember:
    species: str
    item: str | None = None
    ability: str | None = None
    # Champions' name for Nature.
    stat_alignment: str | None = None
    stat_points: dict[str, int] | None = None
    moves: list[str] = field(default_factory=list)
    notes: str | None = None
    # Anything the source supplied that we deliberately do not model —
    # e.g. a Tera Type line, which does not exist in Champions. Kept rather
    # than dropped so nothing is silently lost.
    extra: dict = field(default_factory=dict)


@dataclass
class NormalizedTeam:
    source_key: str
    # Stable within the source. Re-ingesting the same key updates in place.
    source_team_key: str
    format_key: str
    members: list[NormalizedMember]
    name: str | None = None
    source_url: str | None = None
    published_on: date | None = None
    popularity: int | None = None
    player_name: str | None = None
    placement: str | None = None
    extra: dict = field(default_factory=dict)

    def validate(self) -> list[str]:
        """Structural problems. Returns human-readable messages, never raises."""
        problems: list[str] = []
        if len(self.members) != 6:
            problems.append(f"expected 6 Pokemon, got {len(self.members)}")
        if not self.source_team_key:
            problems.append("missing source_team_key")
        for i, m in enumerate(self.members, start=1):
            if not m.species:
                problems.append(f"slot {i}: missing species")
            if len(m.moves) > 4:
                problems.append(f"slot {i}: {len(m.moves)} moves (max 4)")
            problems.extend(f"slot {i}: {p}" for p in _check_stat_points(m.stat_points))
        return problems


def _check_stat_points(sp: dict[str, int] | None) -> list[str]:
    if not sp:
        return []
    problems = []
    for k, v in sp.items():
        if k not in STAT_KEYS:
            problems.append(f"unknown stat '{k}'")
        elif not 0 <= v <= SP_PER_STAT_MAX:
            problems.append(f"{k}={v} outside 0-{SP_PER_STAT_MAX}")
    total = sum(v for k, v in sp.items() if k in STAT_KEYS)
    if total > SP_TOTAL_MAX:
        problems.append(f"stat points total {total} exceeds {SP_TOTAL_MAX}")
    return problems


def evs_to_stat_points(evs: dict[str, int]) -> dict[str, int]:
    """Convert a legacy EV spread to Champions stat points (1 SP = 8 EVs).

    Rounds down; a 252 EV investment becomes 31 SP, not 32. Sources exporting
    in the old format are inherently approximate here, which is why the
    conversion is recorded in the build's `extra`.
    """
    # Filter on the converted value, not the original: 4 EVs converts to 0 SP,
    # and storing an explicit zero would make two identical spreads produce
    # different build fingerprints.
    converted = {k: v // EVS_PER_SP for k, v in evs.items() if k in STAT_KEYS}
    return {k: v for k, v in converted.items() if v > 0}
