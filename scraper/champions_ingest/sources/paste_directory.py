"""Ingest teams from local paste files.

This is the MVP's real ingestion path and it touches no third-party site: you
drop exported team pastes into a directory and run the CLI. That makes it both
the honest bootstrap for a cold database and the reference implementation for
what a source looks like.

File format — one file per team, `---` separating teams if you put several in
one file. Optional YAML-ish front matter supplies the metadata a paste cannot
carry on its own:

    name: Bo3 Worlds Top 8
    player: A. Player
    placement: Top 8
    date: 2026-07-14
    popularity: 312
    url: https://example.com/teams/123
    ---
    Incineroar @ Sitrus Berry
    Ability: Intimidate
    SP: 32 HP / 8 Atk / 26 SpD
    Careful Nature
    - Fake Out
    ...
"""

from __future__ import annotations

import pathlib
import re
from collections.abc import Iterator
from datetime import date, datetime

from ..core.models import NormalizedTeam
from ..parsers.showdown_paste import parse_team
from .base import Source

TEAM_SEPARATOR = re.compile(r"^===+$", re.MULTILINE)
FRONT_MATTER = re.compile(r"^(.*?)^---\s*$", re.MULTILINE | re.DOTALL)


class PasteDirectorySource(Source):
    key = "local-pastes"
    name = "Local Team Pastes"
    url = None
    license_note = "Local files supplied by the operator. No third-party access."
    automated_access_allowed = True
    enabled = True

    def __init__(self, directory: pathlib.Path | str = None):
        self.directory = pathlib.Path(
            directory or pathlib.Path(__file__).resolve().parents[2] / "data" / "inbox"
        )

    def fetch(self, format_key: str) -> Iterator[NormalizedTeam]:
        if not self.directory.exists():
            return
        for path in sorted(self.directory.glob("**/*.txt")):
            text = path.read_text(encoding="utf-8")
            chunks = TEAM_SEPARATOR.split(text)
            for i, chunk in enumerate(chunks):
                chunk = chunk.strip()
                if not chunk:
                    continue
                key = path.stem if len(chunks) == 1 else f"{path.stem}#{i + 1}"
                team = self._parse(chunk, key, format_key)
                if team is not None:
                    yield team

    def _parse(self, chunk: str, key: str, format_key: str) -> NormalizedTeam | None:
        meta: dict[str, str] = {}
        body = chunk

        fm = FRONT_MATTER.match(chunk)
        if fm:
            for line in fm.group(1).strip().split("\n"):
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.strip()
            body = chunk[fm.end():].strip()

        members = parse_team(body)
        if not members:
            return None

        return NormalizedTeam(
            source_key=self.key,
            source_team_key=meta.get("id", key),
            format_key=format_key,
            members=members,
            name=meta.get("name"),
            source_url=meta.get("url"),
            published_on=_parse_date(meta.get("date")),
            popularity=_parse_int(meta.get("popularity")),
            player_name=meta.get("player"),
            placement=meta.get("placement"),
        )


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_int(raw: str | None) -> int | None:
    if not raw:
        return None
    try:
        return int(raw.strip())
    except ValueError:
        return None
