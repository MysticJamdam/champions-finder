from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..config import settings
from ..db import get_db
from ..models import Build, BuildMove, Pokemon, Team, TeamPokemon
from ..schemas import TeamDetailOut, TeamSearchResponse
from ..services import search as search_svc
from ..services.naming import SpeciesResolver
from ..services.serialize import pokemon_out, team_detail, team_summary
from ..services.spreads import find_spread_reference
from .pokemon import legal_pokemon

router = APIRouter(prefix="/api/teams", tags=["teams"])


def _resolve_query(db: Session, raw_terms: list[str], format_key: str) -> tuple[list[Pokemon], list[str]]:
    """Turn free-text query terms into Pokemon rows, reporting what failed."""
    pool = legal_pokemon(db, format_key)
    by_slug = {p.slug: p for p in pool}
    resolver = SpeciesResolver(
        [{"slug": p.slug, "name": p.name, "display_name": p.display_name} for p in pool]
    )

    found: list[Pokemon] = []
    unresolved: list[str] = []
    for term in raw_terms:
        # Numeric terms are ids, which is what the frontend sends.
        if term.isdigit():
            p = db.get(Pokemon, int(term))
            if p is not None:
                found.append(p)
                continue
        hit = resolver.resolve(term)
        if hit is None:
            unresolved.append(term)
        else:
            found.append(by_slug[hit["slug"]])
    return found, unresolved


@router.get("/search", response_model=TeamSearchResponse)
def search_teams(
    pokemon: str = Query(description="Comma-separated Pokemon names or ids, 1-6 of them"),
    # 25, not 50: each row carries six sprites, so the page size sets how many
    # images the browser has to pull. Beyond the first screen or two nobody is
    # scanning results by eye during team preview anyway.
    limit: int = Query(default=25, le=200),
    offset: int = Query(default=0, ge=0),
    format: str = Query(default=None),
    db: Session = Depends(get_db),
) -> TeamSearchResponse:
    """Teams containing ALL of the supplied Pokemon.

    Never returns a team missing any of them. When nothing matches exactly, a
    separately labelled `partial` list is returned so a misread sprite during
    team preview does not dead-end the search.
    """
    format_key = format or settings.active_format
    terms = [t.strip() for t in pokemon.split(",") if t.strip()]
    if not terms:
        raise HTTPException(status_code=400, detail="Supply at least one Pokemon")
    if len(terms) > search_svc.MAX_QUERY_POKEMON:
        raise HTTPException(
            status_code=400,
            detail=f"A team has only {search_svc.MAX_QUERY_POKEMON} Pokemon; "
                   f"got {len(terms)} search terms",
        )

    found, unresolved = _resolve_query(db, terms, format_key)
    if not found:
        return TeamSearchResponse(
            query=[], total=0, exact=[], partial=[], unresolved=unresolved
        )

    # Highlighting reuses exactly the id sets the search matched on.
    matched_form_ids = search_svc.matched_form_ids(db, found)
    teams, total, records = search_svc.search_exact(
        db, found, format_key, limit=limit, offset=offset
    )

    partial_teams: list[Team] = []
    if not teams and offset == 0:
        partial_teams = search_svc.search_partial(db, found, format_key)

    return TeamSearchResponse(
        query=[pokemon_out(p) for p in found],
        total=total,
        total_records=records,
        exact=[team_summary(t, matched_form_ids, len(found)) for t in teams],
        partial=[team_summary(t, matched_form_ids, len(found)) for t in partial_teams],
        unresolved=unresolved,
    )


@router.get("/{team_id}", response_model=TeamDetailOut)
def get_team(team_id: int, db: Session = Depends(get_db)) -> TeamDetailOut:
    stmt = (
        select(Team)
        .where(Team.id == team_id)
        .options(
            joinedload(Team.source),
            joinedload(Team.format),
            selectinload(Team.members).joinedload(TeamPokemon.pokemon).joinedload(Pokemon.base),
            selectinload(Team.members).joinedload(TeamPokemon.base_pokemon),
            selectinload(Team.members).joinedload(TeamPokemon.build).joinedload(Build.item),
            selectinload(Team.members)
            .joinedload(TeamPokemon.build)
            .selectinload(Build.build_moves)
            .joinedload(BuildMove.move),
        )
    )
    team = db.execute(stmt).unique().scalar_one_or_none()
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found")

    # A team from a source that publishes no spreads can borrow one from an
    # identical published list, clearly attributed rather than merged in.
    return team_detail(team, spread_ref=find_spread_reference(db, team))
