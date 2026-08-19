from __future__ import annotations

from ..config import settings
from ..models import Build, Pokemon, Team
from ..schemas import (
    BuildOut,
    ItemOut,
    MoveOut,
    PokemonOut,
    SourceOut,
    TeamDetailOut,
    TeamMemberOut,
    TeamSummaryOut,
)


def sprite_url(p: Pokemon) -> str:
    return f"{settings.sprite_base_url}/{p.sprite_id}.png"


def pokemon_out(p: Pokemon) -> PokemonOut:
    return PokemonOut(
        id=p.id,
        slug=p.slug,
        name=p.name,
        display_name=p.display_name,
        base_id=p.base_id,
        base_slug=p.base_slug,
        form_slug=p.form_slug,
        dex_no=p.dex_no,
        sprite_url=sprite_url(p),
        is_mega=p.is_mega,
    )


def build_out(b: Build | None) -> BuildOut | None:
    if b is None:
        return None
    return BuildOut(
        item=ItemOut.model_validate(b.item) if b.item else None,
        ability=b.ability,
        stat_alignment=b.stat_alignment,
        stat_points=b.stat_points,
        moves=[MoveOut.model_validate(bm.move) for bm in b.build_moves],
        notes=b.notes,
        extra=b.extra or {},
    )


def team_summary(
    team: Team,
    matched_form_ids: set[int] | None,
    searched: int,
    include_builds: bool = False,
) -> TeamSummaryOut:
    # Search rows render six sprites and nothing else, so builds stay unloaded.
    # Populating them here would trigger an N+1 across every result.
    #
    # Highlighting uses exactly the id set the search matched on, so a slot
    # lights up only when it is what was actually asked for — Ninetales-Alola
    # does not light up for a Ninetales search.
    forms = matched_form_ids or set()
    members = [
        TeamMemberOut(
            slot=m.slot,
            pokemon=pokemon_out(m.pokemon),
            base_pokemon=pokemon_out(m.base_pokemon) if include_builds else None,
            matched=m.pokemon_id in forms,
            build=build_out(m.build) if include_builds else None,
        )
        for m in team.members
    ]
    return TeamSummaryOut(
        id=team.id,
        name=team.name,
        source=SourceOut.model_validate(team.source),
        source_url=team.source_url,
        published_on=team.published_on,
        popularity=team.popularity,
        player_name=team.player_name,
        placement=team.placement,
        match_count=sum(1 for m in members if m.matched),
        searched_count=searched,
        members=members,
        appearances=team.species_count or 1,
        also_seen_count=max(0, (team.species_count or 1) - 1),
    )


def team_detail(team: Team, spread_ref=None) -> TeamDetailOut:
    base = team_summary(team, None, 0, include_builds=True)
    from ..schemas import FormatOut, SpreadReferenceOut

    reference = None
    if spread_ref is not None:
        source_team, by_slot = spread_ref
        # Attached to the slots, flagged, and attributed. Never merged in as if
        # it were this team's own data.
        for member in base.members:
            sp = by_slot.get(member.slot)
            if sp and member.build is not None and not member.build.stat_points:
                member.build.stat_points = sp
                member.build.stat_points_from_reference = True
        reference = SpreadReferenceOut(
            team_id=source_team.id,
            source=SourceOut.model_validate(source_team.source),
            source_url=source_team.source_url,
            player_name=source_team.player_name,
        )

    return TeamDetailOut(
        **base.model_dump(),
        format=FormatOut.model_validate(team.format),
        species_fingerprint=team.species_fingerprint,
        build_fingerprint=team.build_fingerprint,
        spread_reference=reference,
        extra=team.extra or {},
    )
