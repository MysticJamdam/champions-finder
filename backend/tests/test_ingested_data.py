"""Sanity checks on real ingested data.

These guard against a whole class of ingestion bug that unit tests cannot see:
data that parses cleanly, writes cleanly, and is quietly wrong.
"""

from __future__ import annotations

import json

import pytest
from champions_api.config import settings
from champions_api.db import SessionLocal
from champions_api.models import Build, BuildMove, Format, Pokemon, Team, TeamPokemon
from champions_api.services.naming import slugify
from sqlalchemy import func, select

pytestmark = pytest.mark.integration

# Learnsets come from PokeAPI and will not be perfectly exhaustive for a game
# this new, so a small miss rate is expected and tolerated. Positional
# misalignment — attaching each build to the wrong Pokemon — produces a miss
# rate around 75%, which this catches decisively.
MAX_UNLEARNABLE_RATIO = 0.05


@pytest.fixture(scope="module")
def db():
    session = SessionLocal()
    if session.execute(select(func.count()).select_from(Team)).scalar_one() == 0:
        pytest.skip("no teams ingested")
    yield session
    session.close()


@pytest.fixture(scope="module")
def learnsets() -> dict:
    path = settings.format_path(settings.active_format).parent.parent / (
        f"learnsets.{settings.active_format}.json"
    )
    if not path.exists():
        pytest.skip(f"no learnset data at {path}")
    return json.loads(path.read_text(encoding="utf-8"))["pokemon"]


def test_moves_belong_to_the_pokemon_they_are_attached_to(db, learnsets):
    """Each build's moves must be learnable by that build's species.

    This is the check that catches builds attached to the wrong slot: a source
    listing its six in a different order from its own summary columns, zipped
    positionally, gives Charizard a Whimsicott moveset. Every field is
    individually valid, so nothing else notices.
    """
    from champions_api.models import Move

    move_slugs = {m.id: m.slug for m in db.execute(select(Move)).scalars()}

    rows = db.execute(
        select(TeamPokemon.team_id, Pokemon.slug, BuildMove.move_id)
        .select_from(BuildMove)
        .join(Build, Build.id == BuildMove.build_id)
        .join(TeamPokemon, TeamPokemon.id == Build.team_pokemon_id)
        # Exact form, never the base species as a stand-in: regional forms have
        # genuinely different learnsets (Rotom-Wash learns Hydro Pump, plain
        # Rotom does not).
        .join(Pokemon, Pokemon.id == TeamPokemon.pokemon_id)
    ).all()
    if not rows:
        pytest.skip("no ingested builds carry moves")

    # Scored per team rather than per move. Learnset data has real gaps for a
    # game this new, and those gaps are scattered across slots — but positional
    # misalignment corrupts every slot of one team at once. A per-team ratio
    # separates the two cleanly; a global per-move ratio does not.
    per_team: dict[int, list[int]] = {}
    for team_id, slug, move_id in rows:
        entry = learnsets.get(slug)
        if entry is None or not entry["moves"]:
            continue
        known = {slugify(m) for m in entry["moves"]}
        ms = move_slugs.get(move_id)
        if ms is None:
            continue
        per_team.setdefault(team_id, []).append(0 if ms in known else 1)

    scored = {t: sum(v) / len(v) for t, v in per_team.items() if len(v) >= 8}
    assert len(scored) > 20, "not enough coverage to judge"

    suspect = {t: r for t, r in scored.items() if r > 0.5}
    ratio = len(suspect) / len(scored)
    assert ratio <= MAX_UNLEARNABLE_RATIO, (
        f"{len(suspect)}/{len(scored)} ({ratio:.1%}) teams have most of their moves "
        f"unlearnable by the Pokemon they are attached to — builds are misaligned. "
        f"Worst: {sorted(suspect.items(), key=lambda kv: -kv[1])[:5]}"
    )


def test_stat_point_spreads_are_legal(db):
    """No ingested spread may break the format's 66 total / 32 per stat limits."""
    builds = db.execute(
        select(Build.id, Build.stat_points).where(Build.stat_points.isnot(None))
    ).all()
    if not builds:
        pytest.skip("no ingested spreads")

    bad = []
    for build_id, sp in builds:
        if not isinstance(sp, dict) or not sp:
            continue
        total = sum(sp.values())
        if total > 66 or any(v > 32 or v < 0 for v in sp.values()):
            bad.append((build_id, sp, total))
    assert not bad, f"illegal stat point spreads: {bad[:5]}"


def test_absent_spreads_are_sql_null(db):
    """"No spread supplied" must be SQL NULL, not the JSON value `null`.

    SQLAlchemy's JSON types store Python None as JSON `null` unless told
    otherwise, which makes absence indistinguishable from data to `IS NULL`.
    """
    json_nulls = db.execute(
        select(func.count()).select_from(Build).where(
            Build.stat_points.is_not(None),
            func.jsonb_typeof(Build.stat_points) == "null",
        )
    ).scalar_one()
    assert json_nulls == 0


def test_held_mega_stone_implies_mega_form(db):
    """Holding a Mega Stone must mean the slot records the Mega form.

    Sources publish `Tyranitar @ Tyranitarite`, so if this drifts the app shows
    a Mega Tyranitar team as plain Tyranitar and merges it with the Choice Scarf
    build — two genuinely different teams appearing as one.
    """
    from champions_api.models import Item
    from sqlalchemy.orm import aliased

    # Two aliases of `pokemon`: what the slot records, and what the stone makes.
    Slot = aliased(Pokemon)
    MegaForm = aliased(Pokemon)

    wrong = db.execute(
        select(func.count())
        .select_from(Build)
        .join(Item, Item.id == Build.item_id)
        .join(TeamPokemon, TeamPokemon.id == Build.team_pokemon_id)
        .join(Slot, Slot.id == TeamPokemon.pokemon_id)
        .join(MegaForm, MegaForm.id == Item.mega_pokemon_id)
        .where(
            # the stone belongs to the species holding it...
            MegaForm.base_id == TeamPokemon.base_pokemon_id,
            # ...but the slot was not upgraded to it
            Slot.is_mega.is_(False),
        )
    ).scalar_one()
    assert wrong == 0, f"{wrong} builds hold their Mega Stone without the Mega form"


def test_base_species_search_still_reaches_mega_forms(db):
    """Form-exact identity must not leak into the search index."""
    rows = db.execute(
        select(TeamPokemon.team_id, TeamPokemon.pokemon_id, TeamPokemon.base_pokemon_id)
        .join(Pokemon, Pokemon.id == TeamPokemon.pokemon_id)
        .where(Pokemon.is_mega.is_(True))
        .limit(200)
    ).all()
    if not rows:
        pytest.skip("no mega forms ingested")

    for team_id, mega_id, base_id in rows:
        team = db.get(Team, team_id)
        assert base_id in team.pokemon_ids, "base species missing from search index"
        assert mega_id not in team.pokemon_ids, "mega form leaked into search index"


def test_borrowed_spreads_are_never_written_to_the_team(db):
    """A spread borrowed from a matching list must not land in the database.

    It is shown as a reference, attributed to its source. If it were merged in,
    the corpus would silently gain thousands of spreads no source ever
    published, and nothing downstream could tell them apart.
    """
    from champions_api.models import Source

    limitless = db.execute(
        select(Source).where(Source.key == "limitless-vgc")
    ).scalar_one_or_none()
    if limitless is None:
        pytest.skip("limitless source not ingested")

    # Limitless publishes no stat points, so none of its builds may have any.
    leaked = db.execute(
        select(func.count())
        .select_from(Build)
        .join(TeamPokemon, TeamPokemon.id == Build.team_pokemon_id)
        .join(Team, Team.id == TeamPokemon.team_id)
        .where(Team.source_id == limitless.id, Build.stat_points.isnot(None))
    ).scalar_one()
    assert leaked == 0, f"{leaked} Limitless builds have spreads its source never published"


def test_spread_reference_matches_slot_for_slot(db):
    """A borrowed spread must land on the right Pokemon.

    The two lists order their six differently, so this is matched on the build
    signature rather than slot position.
    """
    from champions_api.services.spreads import find_spread_reference

    # Only a spread-less team can borrow, and those that find a match are a few
    # percent of the corpus — an arbitrary slice of 400 teams contained none of
    # them, and the check skipped itself precisely when the feature was live.
    #
    # Scoped to one format and ordered, so this either runs or skips for a
    # reason, rather than varying with whatever order Postgres returns rows in:
    # an unordered LIMIT over two regulations made the same test skip on one
    # run and pass on the next.
    spreadless = (
        select(TeamPokemon.team_id)
        .join(Build, Build.team_pokemon_id == TeamPokemon.id)
        .where(Build.stat_points.is_(None))
    )
    candidates = db.execute(
        select(Team)
        .join(Format, Format.id == Team.format_id)
        .where(
            Format.key == settings.active_format,
            Team.loadout_fingerprint.isnot(None),
            Team.id.in_(spreadless),
        )
        .order_by(Team.id)
        .limit(2000)
    ).scalars().all()

    checked = 0
    for team in candidates:
        ref = find_spread_reference(db, team)
        if ref is None:
            continue
        source_team, by_slot = ref
        checked += 1
        by_slot_species = {m.slot: m.pokemon_id for m in team.members}
        source_species = {m.pokemon_id for m in source_team.members}
        for slot in by_slot:
            assert by_slot_species[slot] in source_species, (
                "borrowed a spread for a Pokemon the source list does not contain"
            )
        if checked >= 5:
            break

    if not checked:
        pytest.skip("no team currently borrows a spread")


def test_every_team_has_exactly_six_slots(db):
    bad = db.execute(
        select(TeamPokemon.team_id, func.count())
        .group_by(TeamPokemon.team_id)
        .having(func.count() != 6)
    ).all()
    assert not bad, f"teams without exactly 6 members: {bad[:5]}"


def test_search_array_matches_membership(db):
    """`teams.pokemon_ids` must stay in sync with `team_pokemon`.

    It is denormalized, so nothing but the ingest transaction keeps it true —
    and if it drifts, search silently returns wrong results.
    """
    teams = db.execute(select(Team).limit(400)).scalars().all()
    for t in teams:
        actual = sorted(
            {
                r
                for r in db.execute(
                    select(TeamPokemon.base_pokemon_id).where(TeamPokemon.team_id == t.id)
                ).scalars()
            }
        )
        assert list(t.pokemon_ids) == actual, f"team {t.id} search array is stale"
