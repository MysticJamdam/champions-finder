"""The regulations this repository knows about.

Every question about a regulation is answered here, from the files in
`shared/data/formats/`: which ones exist, which one is current, when each ran,
and how each ingestion source spells it.

Before this existed the answers were spread across the API settings, both
source adapters, three tools and the tests, and they disagreed: the adapters
offered `reg-ma` even though no `reg-ma.json` had ever been written, so
ingesting it would list tournaments and then fail at the database. A regulation
now exists exactly when its definition file does.

Adding the next regulation is therefore: write `shared/data/formats/reg-md.py`,
run it, and change `current` in `index.json`. Nothing else needs editing.
"""

from __future__ import annotations

import json
import pathlib
from datetime import date
from functools import lru_cache

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
FORMATS_DIR = REPO_ROOT / "shared" / "data" / "formats"
INDEX_PATH = FORMATS_DIR / "index.json"


def format_path(key: str) -> pathlib.Path:
    return FORMATS_DIR / f"{key}.json"


@lru_cache(maxsize=None)
def format_doc(key: str) -> dict:
    """One regulation's definition. Raises if it has none.

    For callers that are *asking whether* a regulation is known — a predicate
    run per tournament, say — use the lookups below instead: they answer "no"
    rather than exiting. This one is for callers that cannot proceed without
    the file, where a clear message beats a KeyError three frames later.
    """
    doc = _doc_or_none(key)
    if doc is None:
        raise SystemExit(
            f"No format definition at {format_path(key)}. "
            f"Known regulations: {', '.join(known_keys()) or 'none'}"
        )
    return doc


@lru_cache(maxsize=None)
def _doc_or_none(key: str) -> dict | None:
    path = format_path(key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


@lru_cache(maxsize=None)
def known_keys() -> tuple[str, ...]:
    """Every regulation with a definition file, newest first."""
    docs = []
    for path in FORMATS_DIR.glob("*.json"):
        if path.name == INDEX_PATH.name:
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if doc.get("key"):
            docs.append((doc.get("starts_on") or "", doc["key"]))
    return tuple(key for _, key in sorted(docs, reverse=True))


@lru_cache(maxsize=None)
def current_key() -> str:
    """The regulation everything defaults to.

    `ACTIVE_FORMAT` in the environment overrides this per machine; see config.py.
    """
    if INDEX_PATH.exists():
        current = json.loads(INDEX_PATH.read_text(encoding="utf-8")).get("current")
        if current:
            return current
    # No index: the newest regulation that has a definition is the sane guess,
    # and it is still a single answer rather than a constant in each caller.
    keys = known_keys()
    if not keys:
        raise SystemExit(f"No format definitions in {FORMATS_DIR}")
    return keys[0]


def source_config(key: str, source_key: str) -> dict:
    """How one ingestion source names this regulation, if it can fetch it.

    Empty for a regulation with no definition, which is the honest answer: no
    source can fetch a regulation this repository cannot describe.
    """
    doc = _doc_or_none(key) or {}
    return (doc.get("sources") or {}).get(source_key, {})


def window(key: str) -> tuple[date | None, date | None]:
    """The regulation's own start and end dates, or (None, None) if unknown."""
    doc = _doc_or_none(key) or {}
    return (_as_date(doc.get("starts_on")), _as_date(doc.get("ends_on")))


def _as_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None
