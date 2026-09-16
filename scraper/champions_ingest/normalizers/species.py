"""Normalize free-text names against what is actually legal in the format.

The resolver is built from the format's legal pool, not the whole Pokedex, so an
illegal species resolves to nothing rather than to a plausible wrong answer.
Anything unresolved is reported by the pipeline and the team is rejected —
a silently mis-resolved species would corrupt search results invisibly.
"""

from __future__ import annotations

from dataclasses import dataclass

from champions_api.models import (
    Format,
    FormatItem,
    FormatMove,
    FormatPokemon,
    Item,
    Move,
    Pokemon,
    PokemonAlias,
)
from champions_api.services.naming import SpeciesResolver, slugify
from sqlalchemy import select
from sqlalchemy.orm import Session


@dataclass
class ResolvedSpecies:
    pokemon: Pokemon
    base: Pokemon


class FormatVocabulary:
    """Everything legal in one format, indexed for fast repeated resolution."""

    def __init__(self, db: Session, format_key: str):
        self.db = db
        self.format = db.execute(
            select(Format).where(Format.key == format_key)
        ).scalar_one_or_none()
        if self.format is None:
            raise SystemExit(
                f"Format '{format_key}' is not loaded. "
                f"Run: python -m champions_api.seeds.load_reference --format {format_key}"
            )

        self.pokemon: dict[str, Pokemon] = {
            p.slug: p
            for p in db.execute(
                select(Pokemon)
                .join(FormatPokemon, FormatPokemon.pokemon_id == Pokemon.id)
                .where(FormatPokemon.format_id == self.format.id)
            ).scalars()
        }
        # Recorded alternate spellings, keyed by species. Without this the
        # alias table is written by the reference loader and never read, and
        # the resolution ladder documented in naming.py has a missing rung.
        alias_rows = db.execute(
            select(PokemonAlias).where(
                PokemonAlias.pokemon_id.in_([p.id for p in self.pokemon.values()])
            )
        ).scalars()
        by_pokemon: dict[int, list[str]] = {}
        for a in alias_rows:
            by_pokemon.setdefault(a.pokemon_id, []).append(a.alias)

        self._species_resolver = SpeciesResolver(
            [
                {
                    "slug": p.slug,
                    "name": p.name,
                    "display_name": p.display_name,
                    "aliases": by_pokemon.get(p.id, []),
                }
                for p in self.pokemon.values()
            ]
        )

        # Legality is a property of the base species, not of a pool key.
        # A format may list a specific form as its canonical entry — Regulation
        # M-B's "Floette" is Floette-Eternal — which leaves the bare base slug
        # absent from the pool while the species is plainly legal.
        self.legal_base_slugs: set[str] = {p.base_slug for p in self.pokemon.values()}

        # Fallback resolver over the whole Pokedex, for FORMS of legal species.
        #
        # The legal list is written at base-species granularity: it says
        # "Ninetales", "Rotom", "Charizard". Real published teams run
        # Ninetales-Alola, Rotom-Wash and Charizard-Mega-Y, and the item list
        # separately confirms Mega Stones like Charizardite Y are legal. Taking
        # the list literally would reject a third of every real source.
        #
        # So a form is accepted whenever its BASE species is legal. This costs
        # nothing in search correctness — the index is keyed on base species
        # already — and it keeps the exact form for the team sheet.
        self._all_pokemon: dict[str, Pokemon] = {
            p.slug: p for p in db.execute(select(Pokemon)).scalars()
        }
        self._form_resolver = SpeciesResolver(
            [
                {"slug": p.slug, "name": p.name, "display_name": p.display_name}
                for p in self._all_pokemon.values()
                if p.form_slug
            ]
        )

        self.items: dict[str, Item] = {
            i.slug: i
            for i in db.execute(
                select(Item)
                .join(FormatItem, FormatItem.item_id == Item.id)
                .where(FormatItem.format_id == self.format.id)
            ).scalars()
        }
        self._item_resolver = SpeciesResolver(
            [{"slug": i.slug, "name": i.name} for i in self.items.values()]
        )

        # item id -> the Mega form it produces, for upgrading a held stone into
        # the Pokemon it actually becomes.
        self.mega_form_by_item: dict[int, Pokemon] = {
            i.id: self.db.get(Pokemon, i.mega_pokemon_id)
            for i in self.items.values()
            if i.mega_pokemon_id
        }

        self.moves: dict[str, Move] = {
            m.slug: m
            for m in db.execute(
                select(Move)
                .join(FormatMove, FormatMove.move_id == Move.id)
                .where(FormatMove.format_id == self.format.id)
            ).scalars()
        }
        self._move_resolver = SpeciesResolver(
            [{"slug": m.slug, "name": m.name} for m in self.moves.values()]
        )

    def resolve_species(self, raw: str) -> ResolvedSpecies | None:
        # Both vocabularies are asked for an exact answer before either is
        # allowed to guess. The pool is the smaller, more authoritative set, so
        # it goes first — but its fuzzy stage must not pre-empt an exact hit in
        # the other: "meowstic-f" is a 0.94 fuzzy match for pool entry
        # "Meowstic" and an exact match for the form meowstic-female, and the
        # fuzzy answer is the wrong sprite.
        hit = self._species_resolver.resolve_exact(raw)
        if hit is None:
            form = self._form_resolver.resolve_exact(raw)
            resolved = self._legal_form(form["slug"]) if form is not None else None
            if resolved is not None:
                return resolved
            hit = self._species_resolver.resolve(raw)

        if hit is not None:
            p = self.pokemon[hit["slug"]]
            base = self.db.get(Pokemon, p.base_id) if p.base_id else p
            return ResolvedSpecies(pokemon=p, base=base or p)

        # Not in the legal pool. Try to read it as a form of a legal species.
        form = self._form_resolver.resolve(raw)
        if form is not None:
            resolved = self._legal_form(form["slug"])
            if resolved is not None:
                return resolved

        # Still nothing. Some sources use form names the Pokedex does not carry
        # ("Maushold-Four" for maushold-family-of-four, "Sinistcha-Masterpiece").
        # Fall back to the longest leading species name that IS legal, so the
        # team is indexed correctly even though the exact form is lost.
        parts = slugify(raw).split("-")
        for cut in range(len(parts) - 1, 0, -1):
            candidate = "-".join(parts[:cut])
            if candidate in self.pokemon:
                hit = self.pokemon[candidate]
                base = self.db.get(Pokemon, hit.base_id) if hit.base_id else hit
                return ResolvedSpecies(pokemon=hit, base=base or hit)
            if candidate in self.legal_base_slugs:
                base = self._all_pokemon.get(candidate)
                if base is not None:
                    return ResolvedSpecies(pokemon=base, base=base)

        return None

    def _legal_form(self, slug: str) -> ResolvedSpecies | None:
        """A Pokedex form, accepted only when its base species is legal here."""
        p = self._all_pokemon[slug]
        base = self.db.get(Pokemon, p.base_id) if p.base_id else None
        if base is None or base.slug not in self.legal_base_slugs:
            return None
        return ResolvedSpecies(pokemon=p, base=base)

    def mega_form(self, item: Item | None, base: Pokemon) -> Pokemon | None:
        """The Mega this species becomes while holding this stone, if any.

        Sources publish the pre-Mega species plus the stone — Limitless returns
        `Tyranitar @ Tyranitarite` — so without this a Mega Tyranitar team and a
        Choice Scarf Tyranitar team are stored as the same Pokemon. The stone is
        only honoured when it belongs to the species actually holding it, so a
        mismatched pairing is left alone rather than silently transformed.
        """
        if item is None:
            return None
        form = self.mega_form_by_item.get(item.id)
        if form is None or form.base_id != base.id:
            return None
        return form

    def resolve_item(self, raw: str | None) -> Item | None:
        if not raw:
            return None
        if slugify(raw) in self.items:
            return self.items[slugify(raw)]
        hit = self._item_resolver.resolve(raw)
        return self.items[hit["slug"]] if hit else None

    def resolve_move(self, raw: str | None) -> Move | None:
        if not raw:
            return None
        if slugify(raw) in self.moves:
            return self.moves[slugify(raw)]
        hit = self._move_resolver.resolve(raw)
        return self.moves[hit["slug"]] if hit else None
