"""Search behaviour against the live database.

Requires Postgres running with reference data loaded. These assert the one
property the product cannot get wrong: a result must never be missing a
searched Pokemon.
"""

from __future__ import annotations

import pytest
from champions_api.config import settings
from champions_api.db import SessionLocal
from champions_api.models import Format, FormatPokemon, Pokemon, Team, TeamPokemon
from champions_api.services import search as search_svc
from sqlalchemy import func, select

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db():
    session = SessionLocal()
    if session.execute(select(func.count()).select_from(Team)).scalar_one() == 0:
        pytest.skip("no teams ingested; run the dev-sample source first")
    yield session
    session.close()


@pytest.fixture(scope="module")
def sample_team(db) -> Team:
    """A team from the format under test, chosen deterministically.

    The database holds every regulation that has been ingested, and search is
    scoped to one of them. An unordered `LIMIT 1` picked whichever row Postgres
    reached first — an M-B team once M-B was loaded — and searching its six in
    M-C then returned nothing, which reads as the core guarantee failing when
    it is really being asked about the wrong corpus.
    """
    return db.execute(
        select(Team)
        .join(Format, Format.id == Team.format_id)
        .where(Format.key == settings.active_format)
        .order_by(Team.id)
        .limit(1)
    ).scalar_one()


def _mons(db, ids: list[int]) -> list[Pokemon]:
    return list(db.execute(select(Pokemon).where(Pokemon.id.in_(ids))).scalars())


def test_every_exact_result_contains_all_searched(db, sample_team):
    """The core guarantee. A team missing any searched Pokemon is a bug.

    Searched by the team's EXACT forms, not its base species: matching is
    form-exact, so a team running Ninetales-Alola is not found by Ninetales.
    """
    mons = _mons(db, sample_team.form_pokemon_ids[:3])
    wanted = {p.id for p in mons}

    teams, total, _records = search_svc.search_exact(db, mons, settings.active_format)
    assert total >= 1
    for t in teams:
        assert wanted.issubset(set(t.form_pokemon_ids)), (
            f"team {t.id} is missing some of {wanted}"
        )


def test_adding_a_pokemon_never_widens_results(db, sample_team):
    """Results must shrink monotonically as the query grows."""
    mons = _mons(db, sample_team.form_pokemon_ids[:3])
    totals = [
        search_svc.search_exact(db, mons[:n], settings.active_format)[1]
        for n in (1, 2, 3)
    ]
    assert totals[0] >= totals[1] >= totals[2] >= 1


def test_searching_base_species_matches_its_mega(db):
    """Mega Evolution happens in battle, so team preview shows the base form.

    A team running Mega Metagross must be findable by searching Metagross.
    """
    fmt_id = db.execute(
        select(Format.id).where(Format.key == settings.active_format)
    ).scalar_one()
    # Pick a mega that some team actually runs, rather than the first mega in
    # the Pokedex — otherwise this skips for the wrong reason.
    row = db.execute(
        select(TeamPokemon.team_id, TeamPokemon.pokemon_id)
        .join(Pokemon, Pokemon.id == TeamPokemon.pokemon_id)
        .join(Team, Team.id == TeamPokemon.team_id)
        .where(Pokemon.is_mega.is_(True), Team.format_id == fmt_id)
        .limit(1)
    ).first()
    if row is None:
        pytest.skip("no ingested team uses a mega form")

    team = db.get(Team, row.team_id)
    mega = db.get(Pokemon, row.pokemon_id)
    base = db.get(Pokemon, mega.base_id)
    assert base is not None
    _, total, _records = search_svc.search_exact(db, [base], settings.active_format)
    assert total >= 1
    # The mega form's id is never what the search index stores.
    assert mega.id not in team.pokemon_ids
    assert base.id in team.pokemon_ids


def _nth_team(db, n: int) -> Team:
    """The nth team of the format under test — same reason as `sample_team`."""
    return db.execute(
        select(Team)
        .join(Format, Format.id == Team.format_id)
        .where(Format.key == settings.active_format)
        .order_by(Team.id)
        .offset(n)
        .limit(1)
    ).scalar_one()


def test_partial_ranks_by_overlap(db, sample_team):
    a = _nth_team(db, 3)
    b = _nth_team(db, 30)
    mons = _mons(db, [a.pokemon_ids[0], b.pokemon_ids[0], b.pokemon_ids[1]])
    wanted = {p.base_id or p.id for p in mons}

    results = search_svc.search_partial(db, mons, settings.active_format)
    overlaps = [len(wanted & set(t.pokemon_ids)) for t in results]
    assert overlaps == sorted(overlaps, reverse=True)
    assert all(o >= 1 for o in overlaps)


def test_empty_query_returns_nothing(db):
    assert search_svc.search_exact(db, [], settings.active_format) == ([], 0, 0)


def test_results_are_one_row_per_composition(db, sample_team):
    """The same six played by 40 people must not produce 40 rows."""
    mons = _mons(db, sample_team.pokemon_ids[:2])
    teams, distinct, records = search_svc.search_exact(
        db, mons, settings.active_format, limit=200
    )

    fingerprints = [t.species_fingerprint for t in teams]
    assert len(fingerprints) == len(set(fingerprints)), "a composition was listed twice"
    assert len(teams) <= distinct
    # Every collapsed row still accounts for its source records.
    assert records >= distinct
    for t in teams:
        assert t.species_count >= 1


def test_forms_are_searched_separately(db):
    """Every form is a distinct sprite at team preview, so it is a distinct search.

    Searching Ninetales must not return Ninetales-Alola teams, and vice versa.
    """
    pool = {
        p.slug: p
        for p in db.execute(
            select(Pokemon)
            .join(FormatPokemon, FormatPokemon.pokemon_id == Pokemon.id)
            .join(Format, Format.id == FormatPokemon.format_id)
            .where(Format.key == settings.active_format)
        ).scalars()
    }
    pairs = [("ninetales", "ninetales-alola"), ("rotom", "rotom-wash")]
    checked = 0
    for base_slug, form_slug in pairs:
        base, form = pool.get(base_slug), pool.get(form_slug)
        if base is None or form is None:
            continue
        checked += 1

        base_teams, _, _ = search_svc.search_exact(
            db, [base], settings.active_format, limit=200
        )
        form_teams, _, _ = search_svc.search_exact(
            db, [form], settings.active_format, limit=200
        )
        for t in base_teams:
            assert form.id not in t.form_pokemon_ids or base.id in t.form_pokemon_ids
        for t in form_teams:
            assert form.id in t.form_pokemon_ids, f"{form_slug} search returned a team without it"

        base_ids = {t.id for t in base_teams}
        form_ids = {t.id for t in form_teams}
        assert base_ids != form_ids, f"{base_slug} and {form_slug} returned identical results"

    if not checked:
        pytest.skip("neither form pair is in the pool")


def test_base_pick_still_reaches_its_mega(db):
    """Mega Evolution is the one form you cannot see at preview.

    So a base pick must still return the Mega builds, even though every other
    form is matched exactly.
    """
    mega = db.execute(
        select(Pokemon)
        .join(FormatPokemon, FormatPokemon.pokemon_id == Pokemon.id)
        .join(Format, Format.id == FormatPokemon.format_id)
        .where(Format.key == settings.active_format, Pokemon.is_mega.is_(True))
    ).scalars().first()
    if mega is None:
        pytest.skip("no mega forms in the pool")
    base = db.get(Pokemon, mega.base_id)

    _, base_total, base_records = search_svc.search_exact(db, [base], settings.active_format)
    _, mega_total, mega_records = search_svc.search_exact(db, [mega], settings.active_format)
    if mega_records == 0:
        pytest.skip(f"no teams run {mega.slug}")
    # The base search is a superset: it covers the Mega builds and the others.
    assert base_records >= mega_records


def test_recurring_compositions_rank_above_one_offs(db, sample_team):
    mons = _mons(db, sample_team.pokemon_ids[:2])
    teams, _, _ = search_svc.search_exact(db, mons, settings.active_format, limit=200)
    # popularity is NULL across the real sources, so species_count carries the
    # ordering and must be non-increasing.
    unpopular = [t for t in teams if t.popularity is None]
    counts = [t.species_count for t in unpopular]
    assert counts == sorted(counts, reverse=True)
