"""On-disk cache for immutable remote documents.

Some sources are a single index plus one request per team. Fetching ~700 of
those politely takes a couple of minutes no matter how it is arranged, and
paying that on every run is the difference between an ingest you can iterate on
and one you schedule and walk away from.

A Pokepaste at a given id never changes — it is a permalink to a fixed document
— so it only ever needs fetching once. Re-runs then cost the index request and
the database write, which is seconds.

Only use this for content that genuinely cannot change. Anything with a mutable
URL (a listing, a standings table, a sheet) must be fetched fresh every time.
"""

from __future__ import annotations

import hashlib
import pathlib

DEFAULT_DIR = pathlib.Path(__file__).resolve().parents[2] / "data" / "cache"


class DocumentCache:
    def __init__(self, namespace: str, directory: pathlib.Path | str | None = None):
        self.dir = pathlib.Path(directory or DEFAULT_DIR) / namespace
        self.dir.mkdir(parents=True, exist_ok=True)
        self.hits = 0
        self.misses = 0

    def _path(self, key: str) -> pathlib.Path:
        return self.dir / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]}.bin"

    def get(self, key: str) -> bytes | None:
        path = self._path(key)
        if not path.exists():
            self.misses += 1
            return None
        try:
            data = path.read_bytes()
        except OSError:
            self.misses += 1
            return None
        self.hits += 1
        return data

    def put(self, key: str, body: bytes) -> None:
        # Write to a temp name then replace, so an interrupted run cannot leave
        # a truncated document behind that later reads as valid.
        path = self._path(key)
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_bytes(body)
            tmp.replace(path)
        except OSError:
            pass

    def clear(self) -> int:
        removed = 0
        for path in self.dir.glob("*.bin"):
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
        return removed
