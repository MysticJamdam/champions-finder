from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict


class PokemonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    display_name: str
    base_id: int | None
    base_slug: str
    form_slug: str | None
    dex_no: int
    sprite_url: str
    is_mega: bool


class MoveOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    is_mega_stone: bool


class BuildOut(BaseModel):
    """No `ivs` and no `tera_type` — see models.Build."""

    item: ItemOut | None = None
    ability: str | None = None
    stat_alignment: str | None = None
    stat_points: dict[str, int] | None = None
    # True when stat_points came from an identical published list rather than
    # from this team's own source. The UI must say so.
    stat_points_from_reference: bool = False
    moves: list[MoveOut] = []
    notes: str | None = None
    extra: dict = {}


class TeamMemberOut(BaseModel):
    slot: int
    pokemon: PokemonOut
    # Only sent on the detail view. Search results render six sprites per row
    # and nothing else, so shipping a second full species object per slot
    # roughly doubled the response for data the list never reads.
    base_pokemon: PokemonOut | None = None
    matched: bool = False
    build: BuildOut | None = None


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    name: str
    url: str | None
    is_sample: bool


class FormatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    name: str
    game: str
    starts_on: date | None
    ends_on: date | None
    rules: dict
    provenance: dict


class TeamSummaryOut(BaseModel):
    id: int
    name: str | None
    source: SourceOut
    source_url: str | None
    published_on: date | None
    popularity: int | None
    player_name: str | None
    placement: str | None
    match_count: int
    searched_count: int
    members: list[TeamMemberOut]
    # How many published source records use this exact six. The real sources
    # publish no usage counts, so this — not `popularity` — is usually the
    # signal behind the ranking.
    appearances: int = 1
    # Same figure minus this record, for "also seen on N others".
    also_seen_count: int = 0


class SpreadReferenceOut(BaseModel):
    """Where a borrowed spread came from.

    Present only when this team's source published no spreads and an identical
    published list does. The spreads are attached to `TeamMemberOut.build` with
    `stat_points_from_reference` set, never merged in silently.
    """

    team_id: int
    source: SourceOut
    source_url: str | None = None
    player_name: str | None = None


class TeamDetailOut(TeamSummaryOut):
    format: FormatOut
    species_fingerprint: str
    build_fingerprint: str
    spread_reference: SpreadReferenceOut | None = None
    extra: dict = {}


class TeamSearchResponse(BaseModel):
    query: list[PokemonOut]
    #: distinct six-Pokemon compositions matched — the number of rows returned
    total: int
    #: individual published source records behind them, always >= total
    total_records: int = 0
    exact: list[TeamSummaryOut]
    # Only populated when `exact` is empty. Teams matching SOME of the query,
    # returned so a misread sprite does not produce a dead end. Never mixed
    # into `exact`.
    partial: list[TeamSummaryOut] = []
    unresolved: list[str] = []
