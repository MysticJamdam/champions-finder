"""Fetch -> normalize -> fingerprint -> write, with a report at the end."""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass, field

from champions_api.db import SessionLocal
from champions_api.services.search import refresh_species_counts

from ..db.writer import ensure_source, write_teams
from ..sources.base import Source

#: Teams per write batch. Bounds how many ORM objects exist at once, so a run
#: costs the same memory whether the source has 700 teams or 30,000.
CHUNK_SIZE = 500


@dataclass
class IngestReport:
    source_key: str
    created: int = 0
    updated: int = 0
    rejected: int = 0
    recounted: int = 0
    seconds: float = 0.0
    rejections: list[tuple[str, list[str]]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.created + self.updated

    def render(self) -> str:
        lines = [
            f"[{self.source_key}] {self.created} created, {self.updated} updated, "
            f"{self.rejected} rejected in {self.seconds:.0f}s"
        ]
        # Rejections repeat heavily across a large run (one bad species can
        # account for hundreds), so they are grouped rather than listed.
        grouped: dict[str, list[str]] = {}
        for key, problems in self.rejections:
            for p in problems:
                grouped.setdefault(p.split(": ", 1)[-1], []).append(key)
        for reason, keys in sorted(grouped.items(), key=lambda kv: -len(kv[1]))[:15]:
            sample = ", ".join(keys[:3])
            more = f" (+{len(keys) - 3} more)" if len(keys) > 3 else ""
            lines.append(f"  {len(keys):5}x {reason}  [{sample}{more}]")
        if len(grouped) > 15:
            lines.append(f"  ... and {len(grouped) - 15} other reasons")
        return "\n".join(lines)


def _chunks(items: Iterator, size: int):
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def run_source(source: Source, format_key: str, dry_run: bool = False) -> IngestReport:
    report = IngestReport(source_key=source.key)
    started = time.monotonic()

    with SessionLocal() as db:
        # Imported here so the vocabulary is built against the same session.
        from ..normalizers.species import FormatVocabulary

        vocab = FormatVocabulary(db, format_key)
        src_row = ensure_source(
            db,
            key=source.key,
            name=source.name,
            url=source.url,
            license_note=source.license_note,
            automated_access_allowed=source.automated_access_allowed,
            is_sample=source.is_sample,
        )

        for batch in _chunks(source.fetch(format_key), CHUNK_SIZE):
            result = write_teams(db, batch, vocab, src_row)
            report.created += result.created
            report.updated += result.updated
            report.rejected += result.rejected
            report.rejections.extend(result.rejections)

            if dry_run:
                db.rollback()
            else:
                # Committed per chunk so a long run makes durable progress and
                # an interruption costs one batch rather than everything.
                db.commit()
            print(
                f"  ... {report.total} written, {report.rejected} rejected "
                f"({time.monotonic() - started:.0f}s)",
                flush=True,
            )

        if not dry_run:
            # Adding a team changes the recurrence count of every team sharing
            # its six, so this is recomputed once at the end rather than per row.
            report.recounted = refresh_species_counts(db)
            db.commit()

    report.seconds = time.monotonic() - started
    return report
