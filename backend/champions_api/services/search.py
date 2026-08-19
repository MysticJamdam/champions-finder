"""Team search.

The core query is relational division: "teams containing ALL of these Pokemon".
Rather than a GROUP BY / HAVING COUNT(DISTINCT ...) aggregation over the join
table, we keep a sorted, deduped array of base species ids on `teams` and use
PostgreSQL's `@>` containment operator against a GIN index. One index scan.
"""

from __future__ import annotations

from sqlalchemy import Select, func, select, text
from sqlalchemy.orm import Session, joinedload, selectinload

from ..models import Format, Pokemon, Team, TeamPokemon

MAX_QUERY_POKEMON = 6


def _term_sets(db: Session, pokemon: list[Pokemon]) -> list[list[int]]:
    """The exact forms each picked Pokemon is allowed to match.

    Matching is form-exact, because every form is visually distinct at team
    preview: Ninetales and Ninetales-Alola are different sprites, so picking one
    must not return the other.

    Mega Evolution is the single exception — it happens *during* the battle, so
    at preview a Tyranitar might be either build. A non-Mega pick therefore also
    accepts the Megas derived from it:

        "Tyranitar"        -> {tyranitar, tyranitar-mega}
        "Mega Tyranitar"   -> {tyranitar-mega}
        "Ninetales"        -> {ninetales}
        "Ninetales-Alola"  -> {ninetales-alola}

    Returns one id-set per picked Pokemon; a team must overlap every set.
    """
    base_ids = {p.base_id or p.id for p in pokemon if not p.is_mega}
    megas_by_base: dict[int, list[int]] = {}
    if base_ids:
        rows = db.execute(
            select(Pokemon.id, Pokemon.base_id).where(
                Pokemon.is_mega.is_(True), Pokemon.base_id.in_(base_ids)
            )
        ).all()
        for mega_id, base_id in rows:
            megas_by_base.setdefault(base_id, []).append(mega_id)

    sets: list[list[int]] = []
    for p in pokemon:
        if p.is_mega:
            sets.append([p.id])
        else:
            sets.append(sorted({p.id, *megas_by_base.get(p.base_id or p.id, [])}))
    return sets


def _loaded(stmt: Select) -> Select:
    return stmt.options(
        joinedload(Team.source),
        selectinload(Team.members)
        .joinedload(TeamPokemon.pokemon)
        .joinedload(Pokemon.base),
        selectinload(Team.members).joinedload(TeamPokemon.base_pokemon),
    )


def matched_form_ids(db: Session, pokemon: list[Pokemon]) -> set[int]:
    """Every form id the query accepts, for highlighting matched slots.

    Shares `_term_sets` with the search itself so the highlight can never
    disagree with what actually matched.
    """
    return {i for s in _term_sets(db, pokemon) for i in s}


def search_exact(
    db: Session,
    pokemon: list[Pokemon],
    format_key: str,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Team], int, int]:
    """Teams containing every supplied Pokemon. Never returns partial matches.

    Returns one row per distinct SIX, not per source record.

    On real data a single strong composition shows up dozens of times — the same
    six played by 49 different people across a fortnight of tournaments. Listing
    each separately buries every other answer under one archetype, and the
    question being asked is "which known team is this?", not "who played it".
    So results are collapsed on `species_fingerprint`, each represented by its
    best-placed record and carrying `species_count` as its recurrence.

    Returns (representative teams, distinct compositions, total source records).
    """
    sets = _term_sets(db, pokemon)
    if not sets:
        return [], 0, 0

    fmt = select(Format.id).where(Format.key == format_key).scalar_subquery()
    # One overlap test per picked Pokemon, ANDed: the team must contain an
    # acceptable form of every term. Each `&&` uses the GIN index on
    # form_pokemon_ids.
    where = [Team.format_id == fmt]
    where.extend(Team.form_pokemon_ids.overlap(s) for s in sets)

    # Both figures in one pass. Counting twice meant scanning the whole match
    # set twice, which on a broad single-Pokemon search is thousands of rows.
    records, distinct = db.execute(
        select(func.count(), func.count(func.distinct(Team.species_fingerprint))).where(*where)
    ).one()

    # One representative id per composition, kept as a subquery rather than
    # materialised in Python: a broad search over a large corpus can pick
    # thousands of representatives, and round-tripping those ids only to send
    # them back as a literal IN list gets slow exactly when it matters.
    reps = (
        select(Team.id)
        .where(*where)
        .distinct(Team.species_fingerprint)
        .order_by(
            Team.species_fingerprint,
            # Within a composition, prefer the record that best evidences it.
            Team.popularity.desc().nullslast(),
            Team.published_on.desc().nullslast(),
            Team.id.desc(),
        )
        .subquery()
    )

    stmt = (
        _loaded(select(Team))
        .where(Team.id.in_(select(reps.c.id)))
        # Every row is an N/N match by construction, so match count is constant
        # and the real ordering is popularity, then how often this exact six
        # recurs, then recency. The middle key does the work in practice: the
        # real sources publish no usage counts.
        .order_by(
            Team.popularity.desc().nullslast(),
            Team.species_count.desc(),
            Team.published_on.desc().nullslast(),
            Team.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    return list(db.execute(stmt).unique().scalars()), distinct, records


def search_partial(
    db: Session,
    pokemon: list[Pokemon],
    format_key: str,
    limit: int = 20,
) -> list[Team]:
    """Fallback for when the exact search finds nothing.

    Ranked by how many of the searched Pokemon each team contains. Only ever
    surfaced in a separately labelled section of the response.
    """
    # Everything collapses to base here. This is already the "you may have
    # misread a sprite" fallback, so being stricter about forms than the exact
    # search would defeat its purpose.
    ids = sorted({p.base_id or p.id for p in pokemon})
    if len(ids) < 2:
        return []

    fmt = select(Format.id).where(Format.key == format_key).scalar_subquery()

    # How many of the searched Pokemon this team contains:
    #   (SELECT count(*) FROM unnest(teams.pokemon_ids) AS x WHERE x IN (...))
    # render_derived() emits `AS alias(x)`; without it Postgres never learns the
    # column name and the reference below fails to resolve.
    unnested = func.unnest(Team.pokemon_ids).table_valued("x").render_derived()
    overlap = (
        select(func.count())
        .select_from(unnested)
        .where(unnested.c.x.in_(ids))
        .correlate(Team)
        .scalar_subquery()
    )

    # Collapsed on composition for the same reason as search_exact.
    reps = (
        select(Team.id)
        .where(Team.format_id == fmt, Team.pokemon_ids.overlap(ids))
        .distinct(Team.species_fingerprint)
        .order_by(
            Team.species_fingerprint,
            Team.popularity.desc().nullslast(),
            Team.published_on.desc().nullslast(),
            Team.id.desc(),
        )
        .subquery()
    )

    stmt = (
        _loaded(select(Team))
        .where(Team.id.in_(select(reps.c.id)))
        .order_by(
            overlap.desc(),
            Team.popularity.desc().nullslast(),
            Team.species_count.desc(),
            Team.published_on.desc().nullslast(),
        )
        .limit(limit)
    )
    return list(db.execute(stmt).unique().scalars())


def refresh_species_counts(db: Session) -> int:
    """Recompute `teams.species_count` for every team.

    Called once at the end of an ingest run rather than maintained per-row,
    because adding one team changes the count for every other team sharing its
    six. Returns the number of rows updated.
    """
    result = db.execute(
        text(
            """
            UPDATE teams t
               SET species_count = c.n
              FROM (
                    SELECT species_fingerprint, count(*) AS n
                      FROM teams
                     GROUP BY species_fingerprint
                   ) c
             WHERE t.species_fingerprint = c.species_fingerprint
               AND t.species_count IS DISTINCT FROM c.n
            """
        )
    )
    return result.rowcount or 0
