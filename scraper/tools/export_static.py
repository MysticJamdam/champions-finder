"""Export the corpus as static JSON for a database-free deployment.

The app is a read-only lookup over a dataset that changes only when the scraper
runs, which is exactly the shape that does not need a database at request time.
Postgres stays the working store — ingestion, dedup, fingerprints and spread
matching all still happen there — but becomes a build-time tool rather than
serving infrastructure.

    python scraper/tools/export_static.py

Everything the app needs at runtime is resolved HERE, not in the browser.
Loadout-matched spread references in particular need the whole corpus to
compute, and shipping the corpus so the browser could compute them would defeat
the point. The browser receives answers, not a query engine.

Raw JSON is written deliberately — every static host compresses on the fly, and
pre-compressed files defeat their content negotiation.
"""

from __future__ import annotations

import json
import pathlib
from collections import defaultdict
from datetime import datetime, timezone

from champions_api.config import settings
from champions_api.db import SessionLocal
from champions_api.models import (
    Build,
    BuildMove,
    Format,
    FormatPokemon,
    Item,
    Move,
    Pokemon,
    Source,
    Team,
    TeamPokemon,
)
from champions_api.services.fingerprint import slot_signature
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

OUT = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "public" / "data"

#: Build detail is split so opening one team fetches tens of kilobytes rather
#: than the whole 11 MB. 64 keeps each shard small without making a team sheet
#: wait on a file that is mostly other teams.
SHARDS = 64


def _payload(m: TeamPokemon) -> dict:
    b = m.build
    return {
        "species_slug": m.pokemon.slug,
        "item_slug": b.item.slug if b and b.item else None,
        "ability": b.ability if b else None,
        "stat_alignment": b.stat_alignment if b else None,
        "move_slugs": sorted(bm.move.slug for bm in b.build_moves) if b else [],
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for stale in OUT.glob("builds-*.json"):
        stale.unlink()

    db = SessionLocal()
    fmt = db.execute(select(Format).where(Format.key == settings.active_format)).scalar_one()

    pool = list(
        db.execute(
            select(Pokemon)
            .join(FormatPokemon, FormatPokemon.pokemon_id == Pokemon.id)
            .where(FormatPokemon.format_id == fmt.id)
            .order_by(Pokemon.dex_no, Pokemon.is_mega, Pokemon.slug)
        ).scalars()
    )

    teams = list(
        db.execute(
            select(Team)
            .where(Team.format_id == fmt.id)
            .options(
                joinedload(Team.source),
                selectinload(Team.members).joinedload(TeamPokemon.pokemon),
                selectinload(Team.members).joinedload(TeamPokemon.build).joinedload(Build.item),
                selectinload(Team.members)
                .joinedload(TeamPokemon.build)
                .selectinload(Build.build_moves)
                .joinedload(BuildMove.move),
            )
        )
        .unique()
        .scalars()
    )

    # ---- reference -------------------------------------------------------
    reference = {
        "format": {
            "key": fmt.key,
            "name": fmt.name,
            "starts_on": str(fmt.starts_on) if fmt.starts_on else None,
            "ends_on": str(fmt.ends_on) if fmt.ends_on else None,
        },
        "sprite_base": settings.sprite_base_url,
        # [id, slug, display_name, base_id, dex_no, sprite_id, is_mega]
        "pokemon": [
            [p.id, p.slug, p.display_name, p.base_id or p.id, p.dex_no, p.sprite_id, int(p.is_mega)]
            for p in pool
        ],
        "items": {
            str(i.id): [i.name, int(i.is_mega_stone)]
            for i in db.execute(select(Item)).scalars()
        },
        "moves": {str(m.id): m.name for m in db.execute(select(Move)).scalars()},
        "sources": {
            str(s.id): [s.key, s.name, int(s.is_sample)]
            for s in db.execute(select(Source)).scalars()
        },
        "shards": SHARDS,
    }

    # ---- spread references, resolved here rather than in the browser -----
    #
    # A team from a source that publishes no spreads can borrow one from an
    # identically-built published list. Finding that match needs every team, so
    # it is done once at export and the result travels with the team.
    def has_spreads(t: Team) -> bool:
        return all(m.build and m.build.stat_points for m in t.members)

    by_loadout: dict[str, list[Team]] = defaultdict(list)
    for t in teams:
        if t.loadout_fingerprint and has_spreads(t):
            by_loadout[t.loadout_fingerprint].append(t)

    references: dict[int, dict] = {}
    for t in teams:
        if has_spreads(t) or not t.loadout_fingerprint:
            continue
        candidates = by_loadout.get(t.loadout_fingerprint, [])
        # Disagreement means the loadout does not determine the spread.
        if not candidates or len({c.build_fingerprint for c in candidates}) > 1:
            continue
        src = candidates[0]
        by_sig = {slot_signature(_payload(m)): m.build.stat_points for m in src.members}
        # Matched on the build itself, never slot position: the two lists order
        # their six differently.
        mapping = {
            m.slot: by_sig[slot_signature(_payload(m))]
            for m in t.members
            if slot_signature(_payload(m)) in by_sig
        }
        if mapping:
            references[t.id] = {
                "slots": mapping,
                "team_id": src.id,
                "source_id": src.source_id,
                "player": src.player_name or "",
            }

    # ---- search index ----------------------------------------------------
    index = [
        [
            t.id,
            t.pokemon_ids,          # base species — how a search matches
            t.form_pokemon_ids,     # exact forms — how a row renders
            t.species_count or 1,
            t.popularity,
            (t.name or "")[:120],
            t.player_name or "",
            t.placement or "",
            str(t.published_on) if t.published_on else "",
            t.source_id,
            t.source_url or "",
            t.species_fingerprint[:16],
        ]
        for t in teams
    ]

    # ---- sharded build detail -------------------------------------------
    shards: dict[int, dict] = defaultdict(dict)
    for t in teams:
        entry = {
            "m": [
                [
                    m.pokemon_id,
                    m.build.item_id if m.build else None,
                    (m.build.ability if m.build else None) or "",
                    (m.build.stat_alignment if m.build else None) or "",
                    m.build.stat_points if m.build else None,
                    [bm.move_id for bm in (m.build.build_moves if m.build else [])],
                ]
                for m in t.members
            ]
        }
        code = (t.extra or {}).get("rental_code")
        if code:
            entry["rental"] = code
        if t.id in references:
            entry["ref"] = references[t.id]
        shards[t.id % SHARDS][t.id] = entry

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "format": fmt.key,
        "teams": len(teams),
        "compositions": len({t.species_fingerprint for t in teams}),
        "borrowed_spreads": len(references),
        "shards": SHARDS,
    }

    def write(name: str, payload) -> int:
        path = OUT / name
        path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        return path.stat().st_size

    sizes = {
        "reference.json": write("reference.json", reference),
        "teams.json": write("teams.json", index),
        "manifest.json": write("manifest.json", manifest),
    }
    shard_total = sum(write(f"builds-{i}.json", shards.get(i, {})) for i in range(SHARDS))

    db.close()
    for name, size in sizes.items():
        print(f"  {name:16} {size / 1024 / 1024:6.2f} MB")
    print(
        f"  {'builds-*.json':16} {shard_total / 1024 / 1024:6.2f} MB across {SHARDS} shards"
        f"  ({shard_total / SHARDS / 1024:.0f} KB each)"
    )
    print(
        f"  {manifest['teams']} teams, {manifest['compositions']} compositions, "
        f"{manifest['borrowed_spreads']} borrowed spreads"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
