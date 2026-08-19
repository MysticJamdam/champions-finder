from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Format, FormatPokemon, Pokemon
from ..schemas import PokemonOut
from ..services.naming import SpeciesResolver, squash
from ..services.serialize import pokemon_out

router = APIRouter(prefix="/api/pokemon", tags=["pokemon"])


def legal_pokemon(db: Session, format_key: str) -> list[Pokemon]:
    stmt = (
        select(Pokemon)
        .join(FormatPokemon, FormatPokemon.pokemon_id == Pokemon.id)
        .join(Format, Format.id == FormatPokemon.format_id)
        .where(Format.key == format_key)
        .order_by(Pokemon.dex_no, Pokemon.is_mega, Pokemon.slug)
    )
    return list(db.execute(stmt).scalars())


@router.get("", response_model=list[PokemonOut])
def list_pokemon(
    db: Session = Depends(get_db),
    format: str = Query(default=None, description="Format key; defaults to the active format"),
) -> list[PokemonOut]:
    """Every legal Pokemon for the format, Mega forms included.

    The frontend fetches this once and filters locally, which is what makes
    autocomplete cost zero network round-trips per keystroke. Viable only
    because the legal pool is small.

    Megas are listed because they are separately searchable: picking
    "Mega Tyranitar" narrows to teams actually built around it, while picking
    "Tyranitar" still returns both builds for the team-preview case.
    """
    return [pokemon_out(p) for p in legal_pokemon(db, format or settings.active_format)]


@router.get("/search", response_model=list[PokemonOut])
def search_pokemon(
    q: str = Query(min_length=1),
    limit: int = Query(default=10, le=50),
    db: Session = Depends(get_db),
    format: str = Query(default=None),
) -> list[PokemonOut]:
    """Server-side name search. Prefix matches rank above substring matches."""
    pool = legal_pokemon(db, format or settings.active_format)
    needle = squash(q)
    if not needle:
        return []

    scored: list[tuple[int, int, Pokemon]] = []
    for p in pool:
        for label in (p.display_name, p.name, p.slug):
            h = squash(label)
            if h.startswith(needle):
                scored.append((0, p.dex_no, p))
                break
            if needle in h:
                scored.append((1, p.dex_no, p))
                break

    if not scored:
        resolver = SpeciesResolver(
            [{"slug": p.slug, "name": p.name, "display_name": p.display_name} for p in pool]
        )
        hit = resolver.resolve(q)
        if hit:
            match = next(p for p in pool if p.slug == hit["slug"])
            return [pokemon_out(match)]
        return []

    scored.sort(key=lambda t: (t[0], t[1]))
    return [pokemon_out(p) for _, _, p in scored[:limit]]


@router.get("/{pokemon_id}", response_model=PokemonOut)
def get_pokemon(pokemon_id: int, db: Session = Depends(get_db)) -> PokemonOut:
    p = db.get(Pokemon, pokemon_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Pokemon not found")
    return pokemon_out(p)
