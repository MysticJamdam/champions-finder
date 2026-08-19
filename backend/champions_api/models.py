"""SQLAlchemy models.

Deliberate deviations from a generic VGC schema, driven by Champions mechanics
(see docs/DESIGN.md section 0):

  * There is no `ivs` column. Champions has no IVs.
  * There is no `tera_type` column. The gimmick is Mega Evolution, which is
    fully expressed by the held Mega Stone plus the Mega form species.
  * `evs` is `stat_points`: 66 total, max 32 per stat.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
# The postgresql ARRAY, not sqlalchemy.ARRAY: the containment (`@>`) and
# overlap (`&&`) operators the search depends on exist only on the dialect type.
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# ---------------------------------------------------------------- reference


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(Text)
    license_note: Mapped[str | None] = mapped_column(Text)
    automated_access_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    # Sample data is flagged here so it can never be mistaken for real ingestion.
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    teams: Mapped[list["Team"]] = relationship(back_populates="source")


class Format(Base):
    __tablename__ = "formats"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    game: Mapped[str] = mapped_column(String(100), default="Pokemon Champions")
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    # Confidence-tagged rules blob copied verbatim from shared/data/formats/*.json.
    # Disputed rules live here as documentation and are never enforced.
    rules: Mapped[dict] = mapped_column(JSONB, default=dict)
    provenance: Mapped[dict] = mapped_column(JSONB, default=dict)


class Pokemon(Base):
    __tablename__ = "pokemon"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    # PokeAPI-style name, e.g. "Metagross-Mega"
    name: Mapped[str] = mapped_column(String(120))
    # Format-facing label, e.g. "Mega Metagross"
    display_name: Mapped[str] = mapped_column(String(120))
    base_slug: Mapped[str] = mapped_column(String(100), index=True)
    # Self-reference to the base species row. Mega Metagross -> Metagross.
    base_id: Mapped[int | None] = mapped_column(ForeignKey("pokemon.id"), index=True)
    form_slug: Mapped[str | None] = mapped_column(String(100))
    dex_no: Mapped[int] = mapped_column(Integer, index=True)
    sprite_id: Mapped[int] = mapped_column(Integer)
    is_mega: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    base: Mapped["Pokemon | None"] = relationship(remote_side=[id])
    aliases: Mapped[list["PokemonAlias"]] = relationship(
        back_populates="pokemon", cascade="all, delete-orphan"
    )


class PokemonAlias(Base):
    """Alternate spellings resolved during ingestion.

    `alias_norm` is lowercased and stripped of everything but a-z0-9, so
    "Mr. Rime", "mr rime" and "MrRime" all collapse to "mrrime".
    """

    __tablename__ = "pokemon_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    pokemon_id: Mapped[int] = mapped_column(ForeignKey("pokemon.id", ondelete="CASCADE"))
    alias: Mapped[str] = mapped_column(String(160))
    alias_norm: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(32), default="source")

    pokemon: Mapped[Pokemon] = relationship(back_populates="aliases")


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    is_mega_stone: Mapped[bool] = mapped_column(Boolean, default=False)
    # The Mega form this stone produces, derived at reference-load time.
    #
    # This is a derivation, not a guess: a Mega Stone exists for exactly one
    # species and the X/Y variants are equally determinate. It is what lets a
    # team running Tyranitar @ Tyranitarite be stored and displayed as Mega
    # Tyranitar — a genuinely different Pokemon from Tyranitar @ Choice Scarf.
    mega_pokemon_id: Mapped[int | None] = mapped_column(ForeignKey("pokemon.id"))

    mega_pokemon: Mapped["Pokemon | None"] = relationship()


class Move(Base):
    __tablename__ = "moves"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))


class FormatPokemon(Base):
    __tablename__ = "format_pokemon"

    format_id: Mapped[int] = mapped_column(ForeignKey("formats.id", ondelete="CASCADE"), primary_key=True)
    pokemon_id: Mapped[int] = mapped_column(ForeignKey("pokemon.id", ondelete="CASCADE"), primary_key=True)


class FormatItem(Base):
    __tablename__ = "format_items"

    format_id: Mapped[int] = mapped_column(ForeignKey("formats.id", ondelete="CASCADE"), primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)


class FormatMove(Base):
    __tablename__ = "format_moves"

    format_id: Mapped[int] = mapped_column(ForeignKey("formats.id", ondelete="CASCADE"), primary_key=True)
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id", ondelete="CASCADE"), primary_key=True)


# ---------------------------------------------------------------- teams


class Team(Base):
    """One observation of a team, from one source.

    The same six Pokemon published on three sites produce three rows sharing a
    `species_fingerprint`. That is intentional: each carries its own popularity
    figure and URL, and those numbers are not comparable across sources.
    """

    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    # Stable identifier within the source. Makes re-ingestion idempotent.
    source_team_key: Mapped[str] = mapped_column(String(200))
    format_id: Mapped[int] = mapped_column(ForeignKey("formats.id", ondelete="CASCADE"), index=True)

    name: Mapped[str | None] = mapped_column(String(300))
    source_url: Mapped[str | None] = mapped_column(Text)
    published_on: Mapped[date | None] = mapped_column(Date)
    popularity: Mapped[int | None] = mapped_column(Integer)
    player_name: Mapped[str | None] = mapped_column(String(200))
    placement: Mapped[str | None] = mapped_column(String(100))

    species_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    build_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    # Same as build_fingerprint but ignoring stat spreads. Lets a team from a
    # source that publishes no spreads (the Limitless API) point at an identical
    # list from one that does (VGCPastes). Never used to merge teams.
    loadout_fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)

    # How many source records share this exact six. Denormalized from
    # species_fingerprint after each ingest run.
    #
    # This is the only usage-like signal the real sources actually support:
    # neither Limitless nor VGCPastes publishes usage counts, so `popularity`
    # is usually NULL and inventing a number for it would make the column a
    # lie. How often a composition recurs across published teams is a real,
    # checkable measure, and it carries the ranking when popularity is absent.
    species_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    # THE search index. Sorted, deduped BASE species ids.
    #
    # Base species, not exact forms, because Mega Evolution happens during the
    # battle: at team preview you see Metagross, never Mega Metagross. A search
    # for Metagross therefore has to match a team running Mega Metagross.
    pokemon_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    # Exact forms, for display and form-specific filtering.
    form_pokemon_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))

    extra: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    source: Mapped[Source] = relationship(back_populates="teams")
    format: Mapped[Format] = relationship()
    members: Mapped[list["TeamPokemon"]] = relationship(
        back_populates="team", cascade="all, delete-orphan", order_by="TeamPokemon.slot"
    )

    __table_args__ = (
        UniqueConstraint("source_id", "source_team_key", name="uq_team_source_key"),
        # The containment index that makes "teams containing ALL of these" fast.
        Index("ix_teams_pokemon_ids_gin", "pokemon_ids", postgresql_using="gin"),
        # Same containment search, but against exact forms — used when the
        # query names a Mega explicitly rather than its base species.
        Index("ix_teams_form_ids_gin", "form_pokemon_ids", postgresql_using="gin"),
        Index("ix_teams_format_popularity", "format_id", "popularity"),
        # Supports collapsing a match set to one row per composition: the
        # DISTINCT ON sorts by fingerprint first, and the trailing columns are
        # the tie-break that picks each composition's representative.
        Index(
            "ix_teams_fingerprint_rank",
            "species_fingerprint",
            "popularity",
            "published_on",
        ),
    )


class TeamPokemon(Base):
    __tablename__ = "team_pokemon"

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True)
    # Exact form as published, e.g. Mega Metagross.
    pokemon_id: Mapped[int] = mapped_column(ForeignKey("pokemon.id"), index=True)
    # Base species, denormalized so result rendering needs no extra join.
    base_pokemon_id: Mapped[int] = mapped_column(ForeignKey("pokemon.id"), index=True)
    slot: Mapped[int] = mapped_column(Integer)

    team: Mapped[Team] = relationship(back_populates="members")
    pokemon: Mapped[Pokemon] = relationship(foreign_keys=[pokemon_id])
    base_pokemon: Mapped[Pokemon] = relationship(foreign_keys=[base_pokemon_id])
    build: Mapped["Build | None"] = relationship(
        back_populates="team_pokemon", cascade="all, delete-orphan", uselist=False
    )

    __table_args__ = (
        UniqueConstraint("team_id", "slot", name="uq_team_slot"),
        CheckConstraint("slot BETWEEN 1 AND 6", name="ck_team_slot_range"),
    )


class Build(Base):
    """Per-slot build detail.

    No IVs (Champions has none) and no Tera type (the gimmick is Mega Evolution).
    Anything a source supplies that we cannot yet model goes in `extra` rather
    than being dropped or guessed at.
    """

    __tablename__ = "builds"

    id: Mapped[int] = mapped_column(primary_key=True)
    team_pokemon_id: Mapped[int] = mapped_column(
        ForeignKey("team_pokemon.id", ondelete="CASCADE"), unique=True
    )
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"))
    ability: Mapped[str | None] = mapped_column(String(120))
    # Champions' name for Nature. Still applies the traditional +10%/-10%.
    stat_alignment: Mapped[str | None] = mapped_column(String(40))
    # {"hp": 0, "atk": 32, "def": 0, "spa": 0, "spd": 2, "spe": 32}
    # 0-32 per stat, 66 total. Validated at ingest, see scraper normalizers.
    #
    # none_as_null is required: SQLAlchemy's JSON types otherwise store Python
    # None as the JSON value `null`, which is indistinguishable from a real
    # spread to `IS NULL`. Sources like the Limitless API supply no spread at
    # all, and "absent" has to stay queryable as SQL NULL.
    stat_points: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    notes: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)

    team_pokemon: Mapped[TeamPokemon] = relationship(back_populates="build")
    item: Mapped[Item | None] = relationship()
    build_moves: Mapped[list["BuildMove"]] = relationship(
        back_populates="build", cascade="all, delete-orphan", order_by="BuildMove.slot"
    )


class BuildMove(Base):
    __tablename__ = "build_moves"

    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id"), index=True)

    build: Mapped[Build] = relationship(back_populates="build_moves")
    move: Mapped[Move] = relationship()

    __table_args__ = (CheckConstraint("slot BETWEEN 1 AND 4", name="ck_move_slot_range"),)
