"""Parser for Showdown-style team pastes.

FLAGGED UNCERTAINTY: I could not confirm what Pokemon Champions' own team
export format looks like. This parser targets the Showdown paste format, which
is the de-facto community interchange format and what most published team
listings use. Two Champions-specific accommodations:

  * `Tera Type:` lines are captured into `extra` and NOT modelled. Champions has
    no Tera; its gimmick is Mega Evolution, expressed through the Mega Stone.
  * `IVs:` lines are captured into `extra` and NOT modelled. Champions has no IVs.

Both are recorded rather than dropped, so if a source turns out to carry real
data in them nothing has been lost.

Champions stat points are read from `SP:` / `Stat Points:` lines. When a paste
carries a legacy `EVs:` line instead, it is converted at 1 SP = 8 EVs and the
conversion is noted in `extra`.
"""

from __future__ import annotations

import re

from ..core.models import (
    SP_PER_STAT_MAX,
    SP_TOTAL_MAX,
    NormalizedMember,
    evs_to_stat_points,
)

STAT_ALIASES = {
    "hp": "hp",
    "atk": "atk",
    "attack": "atk",
    "def": "def",
    "defense": "def",
    "spa": "spa",
    "spatk": "spa",
    "sp. atk": "spa",
    "spd": "spd",
    "spdef": "spd",
    "sp. def": "spd",
    "spe": "spe",
    "speed": "spe",
}

NATURES = {
    "hardy", "lonely", "brave", "adamant", "naughty", "bold", "docile", "relaxed",
    "impish", "lax", "timid", "hasty", "serious", "jolly", "naive", "modest",
    "mild", "quiet", "bashful", "rash", "calm", "gentle", "sassy", "careful",
    "quirky",
}

_SPLIT = re.compile(r"\n\s*\n")


def looks_like_stat_points(values: dict[str, int]) -> bool:
    """Is this spread already Champions stat points, despite an `EVs:` label?

    Pokepaste and other Showdown-derived tools have no concept of stat points,
    so Champions teams exported through them come out labelled `EVs:` while
    carrying SP values:

        EVs: 20 HP / 32 Def / 10 SpA / 4 Spe     <- sums to 66, this is SP
        EVs: 4 HP / 252 Atk / 252 Spe            <- sums to 508, this is EVs

    Dividing the first by 8 would silently destroy the spread, so we
    discriminate on the format's own limits: real stat points can never exceed
    32 in a stat or 66 in total, while any meaningfully invested legacy spread
    breaks both bounds immediately (a single maxed stat is 252).

    A spread small enough to satisfy both readings (e.g. "4 HP") is treated as
    stat points, because leaving values untouched is the recoverable error and
    dividing by 8 is not.
    """
    return (
        all(v <= SP_PER_STAT_MAX for v in values.values())
        and sum(values.values()) <= SP_TOTAL_MAX
    )


def split_pastes(text: str) -> list[str]:
    """Split a file into per-Pokemon blocks (blank-line separated)."""
    return [b.strip() for b in _SPLIT.split(text.replace("\r\n", "\n")) if b.strip()]


def parse_member(block: str) -> NormalizedMember:
    lines = [ln.strip() for ln in block.strip().split("\n") if ln.strip()]
    if not lines:
        raise ValueError("empty block")

    member = NormalizedMember(species="")
    header, *rest = lines

    # "Nickname (Species) (M) @ Item"  /  "Species @ Item"  /  "Species"
    item = None
    if "@" in header:
        header, item = header.rsplit("@", 1)
        item = item.strip() or None
    header = header.strip()
    header = re.sub(r"\s*\((?:M|F)\)\s*$", "", header)

    paren = re.search(r"\(([^)]+)\)\s*$", header)
    if paren:
        # "Sizzler (Incineroar)" -> species is inside the parens
        member.species = paren.group(1).strip()
        nickname = header[: paren.start()].strip()
        if nickname:
            member.extra["nickname"] = nickname
    else:
        member.species = header

    member.item = item

    for line in rest:
        low = line.lower()

        if line.startswith("-"):
            move = line.lstrip("-").strip()
            if move:
                member.moves.append(move)
            continue

        if low.startswith("ability:"):
            member.ability = line.split(":", 1)[1].strip() or None
            continue

        if low.startswith(("sp:", "stat points:", "sps:")):
            member.stat_points = _parse_stat_line(line.split(":", 1)[1])
            continue

        if low.startswith("evs:"):
            values = _parse_stat_line(line.split(":", 1)[1])
            if values:
                if looks_like_stat_points(values):
                    # Already Champions stat points despite the legacy label.
                    member.stat_points = {k: v for k, v in values.items() if v > 0}
                else:
                    member.stat_points = evs_to_stat_points(values)
                    member.extra["converted_from_evs"] = values
            continue

        if low.startswith("ivs:"):
            # Champions has no IVs. Preserved, not modelled.
            member.extra["unmodelled_ivs"] = line.split(":", 1)[1].strip()
            continue

        if low.startswith("tera type:"):
            # Champions has no Tera. Preserved, not modelled.
            member.extra["unmodelled_tera_type"] = line.split(":", 1)[1].strip()
            continue

        if low.startswith("level:"):
            member.extra["level"] = line.split(":", 1)[1].strip()
            continue

        # "Careful Nature" / "Careful Stat Alignment"
        m = re.match(r"^([A-Za-z]+)\s+(nature|stat alignment)$", line, re.IGNORECASE)
        if m and m.group(1).lower() in NATURES:
            member.stat_alignment = m.group(1).capitalize()
            continue

        member.notes = f"{member.notes}\n{line}" if member.notes else line

    return member


def _parse_stat_line(raw: str) -> dict[str, int]:
    """'252 HP / 4 Atk / 252 SpD' or 'HP 32 / Spe 32' -> {'hp': 252, ...}"""
    out: dict[str, int] = {}
    for chunk in raw.split("/"):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.match(r"^(\d+)\s+(.+)$", chunk) or re.match(r"^(.+?)\s+(\d+)$", chunk)
        if not m:
            continue
        a, b = m.group(1), m.group(2)
        value, label = (int(a), b) if a.isdigit() else (int(b), a)
        key = STAT_ALIASES.get(label.strip().lower())
        if key:
            out[key] = value
    return out


def parse_team(text: str) -> list[NormalizedMember]:
    return [parse_member(b) for b in split_pastes(text)]
