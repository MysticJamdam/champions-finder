"""Ingestion CLI.

    python -m champions_ingest.cli list
    python -m champions_ingest.cli run local-pastes
    python -m champions_ingest.cli run local-pastes --dry-run
    python -m champions_ingest.cli purge dev-sample
"""

from __future__ import annotations

import argparse
import sys

from champions_api.config import settings
from champions_api.db import SessionLocal

from .core.pipeline import run_source
from .core.registry import discover
from .db.writer import purge_source


def cmd_list(_: argparse.Namespace) -> int:
    sources = discover()
    if not sources:
        print("no sources registered")
        return 0
    width = max(len(k) for k in sources)
    for key, cls in sorted(sources.items()):
        flags = []
        if not cls.enabled:
            flags.append("DISABLED")
        if cls.is_sample:
            flags.append("SAMPLE")
        if not cls.automated_access_allowed:
            flags.append("ACCESS-NOT-DECLARED")
        suffix = f"  [{', '.join(flags)}]" if flags else ""
        print(f"{key.ljust(width)}  {cls.name}{suffix}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    sources = discover()
    cls = sources.get(args.source)
    if cls is None:
        print(f"unknown source '{args.source}'. Known: {', '.join(sorted(sources))}", file=sys.stderr)
        return 1
    if not cls.enabled:
        print(f"source '{args.source}' is disabled", file=sys.stderr)
        return 1

    source = cls()
    report = run_source(source, args.format, dry_run=args.dry_run)
    print(report.render())
    if args.dry_run:
        print("(dry run — nothing was written)")
    return 0 if report.rejected == 0 else 2


def cmd_purge(args: argparse.Namespace) -> int:
    with SessionLocal() as db:
        n = purge_source(db, args.source)
        db.commit()
    print(f"deleted {n} teams from source '{args.source}'")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="champions-ingest")
    ap.add_argument("--format", default=settings.active_format)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="list registered sources").set_defaults(fn=cmd_list)

    p_run = sub.add_parser("run", help="run one source")
    p_run.add_argument("source")
    p_run.add_argument("--dry-run", action="store_true")
    p_run.set_defaults(fn=cmd_run)

    p_purge = sub.add_parser("purge", help="delete all teams from one source")
    p_purge.add_argument("source")
    p_purge.set_defaults(fn=cmd_purge)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
