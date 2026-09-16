"""Load reference data (Pokedex + format legality) into Postgres.

Idempotent: safe to re-run after updating shared/data. Reference data only —
this never creates teams. Sample teams come from scraper's dev-sample source.

    python -m champions_api.seeds.load_reference
    python -m champions_api.seeds.load_reference --format reg-mc
"""

from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Base, SessionLocal, engine
from ..models import (
    Format,
    FormatItem,
    FormatMove,
    FormatPokemon,
    Item,
    Move,
    Pokemon,
    PokemonAlias,
    Team,
    TeamPokemon,
)
from ..services.naming import SpeciesResolver, slugify, squash

MEGA_STONE_HINT = ("ite", "ite x", "ite y", "ite z")


def load_pokedex(db: Session) -> dict[str, Pokemon]:
    data = json.loads(settings.pokedex_path.read_text(encoding="utf-8"))
    existing = {p.slug: p for p in db.execute(select(Pokemon)).scalars()}

    # Pass 1: rows without base_id (the self-reference needs ids to exist).
    for row in data["pokemon"]:
        p = existing.get(row["slug"])
        if p is None:
            p = Pokemon(slug=row["slug"])
            db.add(p)
            existing[row["slug"]] = p
        p.name = row["name"]
        p.display_name = _display_name(row)
        p.base_slug = row["base_slug"]
        p.form_slug = row["form_slug"]
        p.dex_no = row["dex_no"]
        p.sprite_id = row["sprite_id"]
        p.is_mega = bool(row["form_slug"]) and "mega" in row["form_slug"].split("-")
    db.flush()

    # Pass 2: wire each form to its base species.
    for row in data["pokemon"]:
        p = existing[row["slug"]]
        base = existing.get(row["base_slug"])
        p.base_id = base.id if base else None
    db.flush()
    return existing


def _display_name(row: dict) -> str:
    """PokeAPI writes 'Metagross-Mega'; the format lists say 'Mega Metagross'."""
    form = row["form_slug"]
    if not form:
        return row["name"]
    parts = form.split("-")
    if "mega" in parts:
        rest = [p for p in parts if p != "mega"]
        base = row["base_slug"].replace("-", " ").title()
        suffix = " " + " ".join(p.upper() if len(p) == 1 else p.title() for p in rest) if rest else ""
        return f"Mega {base}{suffix}"
    return row["name"]


def load_format(db: Session, format_key: str, pokedex: dict[str, Pokemon]) -> Format:
    path = settings.format_path(format_key)
    if not path.exists():
        raise SystemExit(f"No format definition at {path}")
    doc = json.loads(path.read_text(encoding="utf-8"))

    fmt = db.execute(select(Format).where(Format.key == doc["key"])).scalar_one_or_none()
    if fmt is None:
        fmt = Format(key=doc["key"])
        db.add(fmt)
    fmt.name = doc["name"]
    fmt.game = doc.get("game", "Pokemon Champions")
    fmt.starts_on = doc.get("starts_on")
    fmt.ends_on = doc.get("ends_on")
    fmt.rules = doc.get("rules", {})
    fmt.provenance = doc.get("provenance", {})
    db.flush()

    resolver = SpeciesResolver(
        [
            {"slug": p.slug, "name": p.name, "display_name": p.display_name}
            for p in pokedex.values()
        ]
    )

    # ---- legal Pokemon
    db.query(FormatPokemon).filter(FormatPokemon.format_id == fmt.id).delete()
    aliases = doc.get("species_aliases") or {}
    # An alias replaces the base entry rather than sitting beside it, so the
    # base must not be re-added below — otherwise the pool carries both under
    # the same label and one Pokemon fragments across two entries.
    aliased_bases = {
        pokedex[a["slug"]].base_slug
        for a in aliases.values()
        if a.get("slug") in pokedex
    }

    unresolved: list[str] = []
    linked: set[int] = set()
    for raw in doc["legal_pokemon"]:
        alias = aliases.get(raw)
        if alias:
            if alias["slug"] not in pokedex:
                print(f"  !! alias target '{alias['slug']}' not in Pokedex", file=sys.stderr)
                continue
            p = pokedex[alias["slug"]]
            if alias.get("display"):
                # Keep the format's own label; only the form behind it changes.
                p.display_name = alias["display"]
        else:
            hit = resolver.resolve(raw)
            if hit is None:
                unresolved.append(raw)
                continue
            p = pokedex[hit["slug"]]

        if p.id not in linked:
            db.add(FormatPokemon(format_id=fmt.id, pokemon_id=p.id))
            linked.add(p.id)
        _ensure_alias(db, p, raw)

        # A team preview shows the base species, so the base must also be
        # searchable even when only the Mega form is explicitly listed.
        if p.base_id and p.base_id not in linked and p.base_slug not in aliased_bases:
            db.add(FormatPokemon(format_id=fmt.id, pokemon_id=p.base_id))
            linked.add(p.base_id)

    if unresolved:
        print(f"  !! {len(unresolved)} unresolved species: {unresolved}", file=sys.stderr)

    # ---- legal items
    db.query(FormatItem).filter(FormatItem.format_id == fmt.id).delete()
    items = {i.slug: i for i in db.execute(select(Item)).scalars()}
    for raw in doc["legal_items"]:
        slug = slugify(raw)
        it = items.get(slug)
        if it is None:
            it = Item(slug=slug, name=raw)
            db.add(it)
            items[slug] = it
            db.flush()
        it.name = raw
        it.is_mega_stone = _is_mega_stone(raw)
        db.add(FormatItem(format_id=fmt.id, item_id=it.id))

    # ---- legal moves
    db.query(FormatMove).filter(FormatMove.format_id == fmt.id).delete()
    moves = {m.slug: m for m in db.execute(select(Move)).scalars()}
    for raw in doc["legal_moves"]:
        slug = slugify(raw)
        mv = moves.get(slug)
        if mv is None:
            mv = Move(slug=slug, name=raw)
            db.add(mv)
            moves[slug] = mv
            db.flush()
        mv.name = raw
        db.add(FormatMove(format_id=fmt.id, move_id=mv.id))

    db.flush()
    return fmt


def link_mega_stones(db: Session, pokedex: dict[str, Pokemon], verbose: bool = True) -> int:
    """Point each Mega Stone at the Mega form it produces.

    Stone names are irregular enough that stripping a suffix does not work:
    Blastoisinite -> blastoise, Sablenite -> sableye, Manectite -> manectric,
    Heracronite -> heracross. So each stone is matched to the base species it
    shares the longest prefix with, among species that actually have a Mega
    form, and lettered variants are resolved by the trailing letter.

    Regulation M-C added a third letter: Absolite Z, Garchompite Z and
    Lucarionite Z sit beside the plain stones those species already had, so the
    letter is what separates Mega Absol from Mega Absol Z. Reading the letter
    off only X and Y would map both stones to the same Mega and leave the three
    new ones unreachable.

    The full mapping is printed because a wrong link here would mislabel a
    Pokemon on every team that holds the stone.
    """
    megas: dict[str, list[Pokemon]] = {}
    for p in pokedex.values():
        if p.is_mega and p.base_slug:
            megas.setdefault(squash(p.base_slug), []).append(p)

    linked = 0
    unmatched: list[str] = []
    mapping: list[tuple[str, str]] = []

    for item in db.execute(select(Item).where(Item.is_mega_stone)).scalars():
        stem = squash(item.name)
        variant = None
        if stem.endswith(("x", "y", "z")) and len(stem) > 4:
            # "charizarditey" -> stem "charizardite", variant "y"
            variant = stem[-1]
            stem = stem[:-1]

        best_key, best_len = None, 0
        for key in megas:
            n = _common_prefix(stem, key)
            if n > best_len:
                best_key, best_len = key, n

        # Five characters is enough to separate every species in the pool while
        # still tolerating the irregular stone spellings above.
        if best_key is None or best_len < 5:
            unmatched.append(item.name)
            continue

        forms = megas[best_key]
        chosen = None
        if variant:
            chosen = next((f for f in forms if f.slug.endswith(f"-{variant}")), None)
        if chosen is None:
            chosen = next((f for f in forms if not f.slug[-2:-1] == "-"), forms[0])

        item.mega_pokemon_id = chosen.id
        mapping.append((item.name, chosen.slug))
        linked += 1

    if verbose:
        for name, slug in sorted(mapping):
            print(f"    {name:22} -> {slug}")
        if unmatched:
            print(f"  !! {len(unmatched)} stones unmatched: {unmatched}", file=sys.stderr)

    db.flush()
    return linked


def add_observed_forms(db: Session, fmt: Format) -> int:
    """Make every form that actually appears in ingested teams searchable.

    The published legal list is written at base-species granularity — it says
    "Ninetales" and "Rotom" — but real teams run Ninetales-Alola and Rotom-Wash,
    and those are different sprites at team preview. If they are not in the pool
    they cannot be typed, so the distinction the data preserves is unreachable
    from the UI.

    Driven by the corpus rather than by enumerating every form of every legal
    species: that would bury autocomplete under Vivillon patterns nobody plays.
    A form only appears once a real team has used it.

    Safe to run against an empty database — it simply adds nothing.
    """
    legal_bases = {
        p.base_id or p.id
        for p in db.execute(
            select(Pokemon)
            .join(FormatPokemon, FormatPokemon.pokemon_id == Pokemon.id)
            .where(FormatPokemon.format_id == fmt.id)
        ).scalars()
    }
    already = set(
        db.execute(
            select(FormatPokemon.pokemon_id).where(FormatPokemon.format_id == fmt.id)
        ).scalars()
    )

    observed = db.execute(
        select(Pokemon)
        .join(TeamPokemon, TeamPokemon.pokemon_id == Pokemon.id)
        .join(Team, Team.id == TeamPokemon.team_id)
        .where(Team.format_id == fmt.id)
        .distinct()
    ).scalars()

    added = 0
    for p in observed:
        if p.id in already or (p.base_id or p.id) not in legal_bases:
            continue
        db.add(FormatPokemon(format_id=fmt.id, pokemon_id=p.id))
        already.add(p.id)
        added += 1

    db.flush()
    return added


def add_reachable_megas(db: Session, fmt: Format) -> int:
    """Add every Mega reachable in this format to its searchable pool.

    A Mega is reachable when both its stone and its base species are legal.
    The published legal list names only sixteen Megas explicitly, so without
    this the pool is arbitrary: Mega Metagross is searchable because the list
    happens to spell it out, while Mega Tyranitar is not — even though
    Tyranitarite is a legal item and Tyranitar a legal species.

    These are additions. The base species stays in the pool beside them,
    because "Tyranitar" and "Mega Tyranitar" are different searches.
    """
    legal_ids = {
        row for row in db.execute(
            select(FormatPokemon.pokemon_id).where(FormatPokemon.format_id == fmt.id)
        ).scalars()
    }
    legal_bases = {
        p.base_id or p.id
        for p in db.execute(select(Pokemon).where(Pokemon.id.in_(legal_ids))).scalars()
    }

    added = 0
    stmt = (
        select(Pokemon)
        .join(Item, Item.mega_pokemon_id == Pokemon.id)
        .join(FormatItem, FormatItem.item_id == Item.id)
        .where(FormatItem.format_id == fmt.id)
    )
    for mega in db.execute(stmt).unique().scalars():
        if mega.id in legal_ids or mega.base_id not in legal_bases:
            continue
        db.add(FormatPokemon(format_id=fmt.id, pokemon_id=mega.id))
        legal_ids.add(mega.id)
        added += 1

    db.flush()
    return added


def _common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _is_mega_stone(name: str) -> bool:
    """Mega Stones are the mechanism for Champions' gimmick, so flag them.

    Matches 'Venusaurite', 'Charizardite X', 'Raichunite Y' while excluding
    berries and the handful of non-stone items ending in similar strings.
    """
    n = name.lower().rstrip()
    if n.endswith(" berry"):
        return False
    stem = n[:-2].strip() if n.endswith((" x", " y", " z")) else n
    return stem.endswith("ite") or stem.endswith("nite")


def _ensure_alias(db: Session, p: Pokemon, raw: str) -> None:
    """Record the format's spelling so ingestion resolves it without fuzzing.

    Re-points an existing alias rather than leaving it: the resolver reads this
    table, so a row left over from a previous format definition would keep
    sending a name to the wrong species.
    """
    norm = squash(raw)
    if not norm:
        return
    existing = db.execute(
        select(PokemonAlias).where(PokemonAlias.alias_norm == norm)
    ).scalar_one_or_none()
    if existing is None:
        db.add(PokemonAlias(pokemon_id=p.id, alias=raw, alias_norm=norm, kind="format"))
    elif existing.pokemon_id != p.id:
        existing.pokemon_id = p.id
        existing.alias = raw
        existing.kind = "format"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default=settings.active_format)
    ap.add_argument(
        "--show-megas",
        action="store_true",
        help="print the derived Mega Stone -> Mega form mapping for review",
    )
    args = ap.parse_args()

    Base.metadata.create_all(engine)

    with SessionLocal() as db:
        print("loading pokedex ...")
        pokedex = load_pokedex(db)
        print(f"  {len(pokedex)} Pokemon rows")

        print(f"loading format {args.format} ...")
        fmt = load_format(db, args.format, pokedex)

        print("linking mega stones to their forms ...")
        n = link_mega_stones(db, pokedex, verbose=args.show_megas)
        print(f"  {n} mega stones linked")

        added = add_reachable_megas(db, fmt)
        print(f"  {added} mega forms added to the pool")

        observed = add_observed_forms(db, fmt)
        print(f"  {observed} forms observed in ingested teams added to the pool")
        db.commit()

        n_mons = db.execute(
            select(FormatPokemon).where(FormatPokemon.format_id == fmt.id)
        ).all()
        print(f"  {fmt.name}: {len(n_mons)} legal Pokemon entries (incl. base species)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
