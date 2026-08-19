"""Mirror the sprites for a format's legal pool into the frontend.

Sprites were hotlinked from the PokeAPI sprite repo, which costs an extra DNS
lookup and TLS handshake to a third-party host and then one request per sprite
against a connection the app does not control. A results page renders ~150 of
them, and at a measured 52 ms median (333 ms tail) that is seconds of waiting
for images that never change.

Mirroring makes them same-origin, cache-controlled, and served over the same
connection as everything else. The pool is only a few hundred entries, so the
whole mirror is a few megabytes fetched once.

    python scraper/tools/fetch_sprites.py --format reg-mb

Note this copies Pokemon sprite assets locally. That is fine for development;
redistributing them from a public deployment is a separate question from
performance and is flagged in docs/DESIGN.md.
"""

from __future__ import annotations

import argparse
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from champions_api.config import settings
from champions_ingest.core.polite import USER_AGENT
from champions_api.db import SessionLocal
from champions_api.models import Format, FormatPokemon, Pokemon
from sqlalchemy import select

UPSTREAM = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon"
DEST = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "public" / "sprites"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default=settings.active_format)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--force", action="store_true", help="re-download existing files")
    args = ap.parse_args()

    with SessionLocal() as db:
        sprite_ids = sorted(
            {
                p.sprite_id
                for p in db.execute(
                    select(Pokemon)
                    .join(FormatPokemon, FormatPokemon.pokemon_id == Pokemon.id)
                    .join(Format, Format.id == FormatPokemon.format_id)
                    .where(Format.key == args.format)
                ).scalars()
            }
        )

    if not sprite_ids:
        print(f"no pool for format '{args.format}' — load reference data first", file=sys.stderr)
        return 1

    DEST.mkdir(parents=True, exist_ok=True)
    todo = [
        i for i in sprite_ids if args.force or not (DEST / f"{i}.png").exists()
    ]
    print(f"{len(sprite_ids)} sprites in pool, {len(todo)} to download -> {DEST}")
    if not todo:
        return 0

    # One keep-alive connection per worker rather than PoliteClient.
    #
    # PoliteClient uses urllib, which opens a fresh TCP+TLS connection for every
    # request — fine for a few hundred API calls spaced seconds apart, but here
    # it meant ~3 s per sprite and a run measured in hours. These are immutable
    # CDN assets on a host whose robots.txt imposes nothing, fetched once, so a
    # pooled connection with a small delay is the right tool.
    import http.client
    import queue
    import time

    work: queue.Queue[int] = queue.Queue()
    for i in todo:
        work.put(i)
    results: queue.Queue[bool] = queue.Queue()
    host = UPSTREAM.split("/")[2]
    path_prefix = "/" + "/".join(UPSTREAM.split("/")[3:])

    def worker() -> None:
        conn = http.client.HTTPSConnection(host, timeout=30)
        while True:
            try:
                sprite_id = work.get_nowait()
            except queue.Empty:
                break
            body = None
            for attempt in range(3):
                try:
                    conn.request("GET", f"{path_prefix}/{sprite_id}.png",
                                 headers={"User-Agent": USER_AGENT, "Connection": "keep-alive"})
                    resp = conn.getresponse()
                    data = resp.read()
                    if resp.status == 200:
                        body = data
                    break
                except Exception:
                    # A dropped keep-alive is normal; rebuild and retry.
                    try:
                        conn.close()
                    except Exception:
                        pass
                    conn = http.client.HTTPSConnection(host, timeout=30)
                    time.sleep(0.3 * (attempt + 1))
            if body:
                tmp = DEST / f"{sprite_id}.png.tmp"
                tmp.write_bytes(body)
                tmp.replace(DEST / f"{sprite_id}.png")
            results.put(bool(body))
            work.task_done()
        conn.close()

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for future in as_completed([pool.submit(worker) for _ in range(args.workers)]):
            future.result()

    ok = failed = 0
    while not results.empty():
        ok += results.get()
    failed = len(todo) - ok

    total = sum(f.stat().st_size for f in DEST.glob("*.png"))
    print(f"  {ok} downloaded, {failed} failed — mirror is {total / 1024 / 1024:.1f} MB")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
