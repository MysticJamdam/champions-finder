"""Borrowing stat spreads across sources.

The Limitless API publishes species, item, ability, nature and moves but no
stat points — that is 26,510 of the corpus's teams with no spread. VGCPastes
publishes the full list including spreads, but only for ~700 teams.

Where a Limitless team's loadout matches a VGCPastes list exactly — all six
species, items, abilities, natures and movesets — the spread is almost certainly
the same: measured on the live corpus, 638 of 641 such loadouts carry exactly
one spread.

That "almost certainly" is why a borrowed spread is **never written onto the
team**. It is returned as a reference, attributed to the list it came from, so
the UI can present it as a matching published spread rather than as this
player's own data. Loadouts whose spreads disagree are skipped entirely.
"""

from __future__ import annotations

from .fingerprint import slot_signature
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..models import Build, BuildMove, Team, TeamPokemon


def _payload(member: TeamPokemon) -> dict:
    b = member.build
    return {
        "species_slug": member.pokemon.slug,
        "item_slug": b.item.slug if b and b.item else None,
        "ability": b.ability if b else None,
        "stat_alignment": b.stat_alignment if b else None,
        "move_slugs": sorted(bm.move.slug for bm in b.build_moves) if b else [],
    }


def find_spread_reference(db: Session, team: Team) -> tuple[Team, dict[int, dict]] | None:
    """A published list with the same loadout that does carry spreads.

    Returns (source team, {slot -> stat_points}) or None.
    """
    if not team.loadout_fingerprint:
        return None
    # Nothing to borrow if this team already has its own spreads.
    if any(m.build and m.build.stat_points for m in team.members):
        return None

    candidates = list(
        db.execute(
            select(Team)
            .where(
                Team.loadout_fingerprint == team.loadout_fingerprint,
                Team.id != team.id,
            )
            .options(
                joinedload(Team.source),
                selectinload(Team.members).joinedload(TeamPokemon.pokemon),
                selectinload(Team.members).joinedload(TeamPokemon.build).joinedload(Build.item),
                selectinload(Team.members)
                .joinedload(TeamPokemon.build)
                .selectinload(Build.build_moves)
                .joinedload(BuildMove.move),
            )
            .limit(20)
        )
        .unique()
        .scalars()
    )
    with_spreads = [
        c for c in candidates if all(m.build and m.build.stat_points for m in c.members)
    ]
    if not with_spreads:
        return None

    # Disagreement means the loadout does not determine the spread, so nothing
    # is offered rather than picking a side.
    if len({c.build_fingerprint for c in with_spreads}) > 1:
        return None

    source_team = with_spreads[0]
    by_signature = {
        slot_signature(_payload(m)): m.build.stat_points for m in source_team.members
    }

    # Matched slot-by-slot on the build itself: two lists order their six
    # differently, so position would attach spreads to the wrong Pokemon.
    mapping: dict[int, dict] = {}
    for m in team.members:
        sp = by_signature.get(slot_signature(_payload(m)))
        if sp:
            mapping[m.slot] = sp

    return (source_team, mapping) if mapping else None
