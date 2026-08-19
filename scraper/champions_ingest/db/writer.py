"""Idempotent DB writes.

Teams are keyed by (source_id, source_team_key), so re-running a source updates
rows in place instead of duplicating them.

Written as a batch rather than row-by-row. The obvious per-team implementation
needs a SELECT to look for an existing row and a flush after every parent insert
to obtain the id its children need — roughly fourteen round-trips per team,
which on a 500-team source costs minutes and completely dominates the HTTP
fetching it is there to persist. Instead:

  * every existing key for the source is loaded once, up front;
  * memberships of teams being replaced are deleted in a single statement,
    letting the FKs' ON DELETE CASCADE clear builds and moves;
  * the whole object graph is built through relationships and flushed once, so
    SQLAlchemy batches the inserts.

The denormalized search arrays on `teams` are still written in the same
transaction as `team_pokemon`, which is the only thing keeping them in sync.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from champions_api.models import Build, BuildMove, Source, Team, TeamPokemon
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..core.models import NormalizedTeam
from ..dedup.fingerprint import build_fingerprint, loadout_fingerprint, species_fingerprint
from ..normalizers.species import FormatVocabulary, ResolvedSpecies


@dataclass
class BatchResult:
    created: int = 0
    updated: int = 0
    rejected: int = 0
    rejections: list[tuple[str, list[str]]] = field(default_factory=list)


def ensure_source(db: Session, key: str, name: str, **kw) -> Source:
    src = db.execute(select(Source).where(Source.key == key)).scalar_one_or_none()
    if src is None:
        src = Source(key=key, name=name)
        db.add(src)
    src.name = name
    for k, v in kw.items():
        setattr(src, k, v)
    db.flush()
    return src


def write_teams(
    db: Session,
    teams: list[NormalizedTeam],
    vocab: FormatVocabulary,
    source: Source,
) -> BatchResult:
    result = BatchResult()

    # ---- resolve everything first; nothing is written for a rejected team
    prepared: list[tuple[NormalizedTeam, list, list]] = []
    for team in teams:
        problems = team.validate()
        resolved = []
        for i, m in enumerate(team.members, start=1):
            hit = vocab.resolve_species(m.species)
            if hit is None:
                problems.append(f"slot {i}: cannot resolve species '{m.species}'")
            resolved.append(hit)

        if problems:
            result.rejected += 1
            result.rejections.append((team.source_team_key, problems))
            continue

        members = []
        for m, r in zip(team.members, resolved):
            item = vocab.resolve_item(m.item)

            # A held Mega Stone makes this a different Pokemon. Sources publish
            # the pre-Mega species plus the stone, so the form is resolved here
            # rather than left for the reader to infer from the item.
            mega = vocab.mega_form(item, r.base)
            if mega is not None:
                r = ResolvedSpecies(pokemon=mega, base=r.base)

            moves = []
            for raw in m.moves:
                mv = vocab.resolve_move(raw)
                if mv is None:
                    # An unrecognised move is not worth rejecting a whole team
                    # over; it is preserved verbatim on the build instead.
                    m.extra.setdefault("unresolved_moves", []).append(raw)
                else:
                    moves.append(mv)
            members.append((m, r, item, moves))
        prepared.append((team, resolved, members))

    if not prepared:
        return result

    # ---- one query for the existing rows THIS batch might replace
    #
    # Scoped to the batch's keys rather than the whole source: at 27k teams,
    # loading every existing row on every chunk would put the entire corpus in
    # the session and defeat the point of chunking.
    keys = [t.source_team_key for t, _, _ in prepared]
    existing: dict[str, Team] = {
        t.source_team_key: t
        for t in db.execute(
            select(Team).where(
                Team.source_id == source.id, Team.source_team_key.in_(keys)
            )
        ).scalars()
    }

    replacing = [
        existing[t.source_team_key].id
        for t, _, _ in prepared
        if t.source_team_key in existing
    ]
    if replacing:
        # One statement; ON DELETE CASCADE clears builds and build_moves.
        db.execute(delete(TeamPokemon).where(TeamPokemon.team_id.in_(replacing)))
        db.flush()

    for team, resolved, members in prepared:
        row = existing.get(team.source_team_key)
        created = row is None
        if created:
            row = Team(source_id=source.id, source_team_key=team.source_team_key)
            db.add(row)
        else:
            # The old rows are gone from the DB; drop the stale collection so
            # the ORM does not try to reconcile it.
            db.expire(row, ["members"])

        row.format_id = vocab.format.id
        row.name = team.name
        row.source_url = team.source_url
        row.published_on = team.published_on
        row.popularity = team.popularity
        row.player_name = team.player_name
        row.placement = team.placement
        # Search index stays on BASE species: at team preview the Mega has not
        # happened yet, so Mega Tyranitar must still be found by "Tyranitar".
        row.pokemon_ids = sorted({r.base.id for _, r, _, _ in members})
        row.form_pokemon_ids = sorted({r.pokemon.id for _, r, _, _ in members})
        # Composition identity, by contrast, is form-exact: a Mega Tyranitar
        # team and a Choice Scarf Tyranitar team are different teams and must
        # not collapse into one row.
        row.species_fingerprint = species_fingerprint(
            [r.pokemon.slug for _, r, _, _ in members]
        )
        payload = [
            {
                "species_slug": r.pokemon.slug,
                "item_slug": item.slug if item else None,
                "ability": m.ability,
                "stat_alignment": m.stat_alignment,
                "stat_points": m.stat_points,
                "move_slugs": [mv.slug for mv in moves],
            }
            for m, r, item, moves in members
        ]
        row.build_fingerprint = build_fingerprint(payload)
        row.loadout_fingerprint = loadout_fingerprint(payload)
        row.extra = team.extra or {}

        # Built through relationships so SQLAlchemy orders and batches the
        # inserts itself, rather than flushing to obtain each parent id.
        row.members = [
            _member(slot, m, r, item, moves)
            for slot, (m, r, item, moves) in enumerate(members, start=1)
        ]

        if created:
            result.created += 1
        else:
            result.updated += 1

    db.flush()
    return result


def _member(slot: int, m, r, item, moves) -> TeamPokemon:
    tp = TeamPokemon(pokemon_id=r.pokemon.id, base_pokemon_id=r.base.id, slot=slot)
    tp.build = Build(
        item_id=item.id if item else None,
        ability=m.ability,
        stat_alignment=m.stat_alignment,
        stat_points=m.stat_points,
        notes=m.notes,
        extra=m.extra or {},
    )
    tp.build.build_moves = [
        BuildMove(slot=i, move_id=mv.id) for i, mv in enumerate(moves[:4], start=1)
    ]
    return tp


def purge_source(db: Session, key: str) -> int:
    src = db.execute(select(Source).where(Source.key == key)).scalar_one_or_none()
    if src is None:
        return 0
    count = len(
        list(db.execute(select(Team.id).where(Team.source_id == src.id)).scalars())
    )
    db.execute(delete(Team).where(Team.source_id == src.id))
    db.flush()
    return count
