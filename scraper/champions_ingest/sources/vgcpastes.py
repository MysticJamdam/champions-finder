"""VGCPastes community repository, via its public Google Sheet.

Access basis (checked 2026-08-15):
  * The repository is a publicly published Google Sheet, linked from VGCPastes'
    own accounts as the canonical way to read it.
  * docs.google.com/robots.txt has `Allow: /spreadsheet`, which takes precedence
    over the trailing `Disallow: /` under longest-match; PoliteClient agrees.
  * Read via the sheet's own CSV export rather than by scraping the rendered
    page: one request for all 700+ teams instead of hundreds.

Two levels of detail:

  sheet only (default)   species, held items, event, rank, date, author, and a
                         link back to the original post. One HTTP request.

  --with-builds          additionally fetches each team's linked Pokepaste for
                         abilities, moves and stat spreads. Hundreds of extra
                         requests, so it is opt-in and rate limited.

Team credit belongs to the listed players; source URLs are preserved on every
row so results always link back.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from collections.abc import Iterator
from datetime import datetime

from champions_api.formats import source_config

from ..core.cache import DocumentCache
from ..core.models import NormalizedMember, NormalizedTeam
from ..parsers.showdown_paste import parse_team
from .base import HttpSource

SHEET_ID = "1axlwmzPA49rYkqXh7zHvAtSP-TKbM0ijGYBPRflLSWw"
GVIZ = "https://docs.google.com/spreadsheets/d/{sheet}/gviz/tq?tqx=out:csv&sheet={tab}"

#: The tab name inside the repository workbook lives in each regulation's own
#: definition, beside everything else that is true about that regulation.
def _sheet_tab(format_key: str) -> str | None:
    return source_config(format_key, "vgcpastes").get("sheet_tab")

# Column layout of the repository sheet. The header row is row index 2 and the
# columns are spaced out for the sheet's own visual grouping, so positions are
# pinned explicitly and validated against the header before use.
COL_TEAM_ID = 0
COL_DESCRIPTION = 1
COL_PLAYER = 3
COL_ITEMS = (7, 10, 13, 16, 19, 22)
COL_POKEPASTE = 24
COL_HAS_EVS = 25
COL_REPLICA_STATUS = 27
# In-game rental code. The single most directly useful field the sheet carries:
# it puts the exact team in your hands rather than describing it.
COL_REPLICA_CODE = 28
COL_DATE = 29
COL_EVENT = 30
COL_RANK = 31
COL_SOURCE_LINK = 32
COL_OWNER = 35
COL_SPECIES = (37, 38, 39, 40, 41, 42)

BLANK = {"", "-", "—", "n/a", "na", "?"}


class VgcPastesSource(HttpSource):
    key = "vgcpastes"
    name = "VGCPastes Repository"
    url = "https://twitter.com/VGCPastes"
    license_note = (
        "Publicly published Google Sheet, read through the sheet's own CSV export. "
        "robots.txt Allow: /spreadsheet permits it. Teams are credited to the listed "
        "players with a link to the original post preserved on every row."
    )
    automated_access_allowed = True
    # A floor, not a worst case. docs.google.com declares Crawl-delay: 1 and
    # PoliteClient raises the spacing to match for that host automatically;
    # pokepast.es declares nothing, so this floor applies there.
    request_delay_seconds = 0.12
    max_workers = 8
    enabled = True

    def __init__(self, with_builds: bool | None = None, max_builds: int | None = None):
        super().__init__()
        self.cache = DocumentCache("pokepaste")
        self.with_builds = (
            with_builds
            if with_builds is not None
            else os.environ.get("VGCPASTES_WITH_BUILDS") == "1"
        )
        self.max_builds = int(max_builds or os.environ.get("VGCPASTES_MAX_BUILDS", 60))

    def fetch(self, format_key: str) -> Iterator[NormalizedTeam]:
        tab = _sheet_tab(format_key)
        if tab is None:
            return

        csv_text = self.client.get_text(
            GVIZ.format(sheet=SHEET_ID, tab=tab.replace(" ", "%20"))
        )
        rows = list(csv.reader(io.StringIO(csv_text)))
        if len(rows) < 4:
            return

        _assert_layout(rows[2])

        teams: list[NormalizedTeam] = []
        paste_urls: dict[str, NormalizedTeam] = {}
        for row in rows[3:]:
            team = self._to_team(row, format_key)
            if team is None:
                continue
            teams.append(team)

            paste_url = _cell(row, COL_POKEPASTE)
            if self.with_builds and paste_url and len(paste_urls) < self.max_builds:
                url = _paste_json_url(paste_url)
                if url and url not in paste_urls:
                    paste_urls[url] = team

        # Pastes are permalinks to fixed documents, so anything already on disk
        # is used directly and only genuinely new teams are fetched. A re-run
        # therefore costs the sheet request and the database write.
        #
        # What is left to fetch goes out concurrently: the requests are
        # independent, so there is no reason to serialise them beyond the
        # per-host spacing PoliteClient still applies.
        outstanding = []
        for url, team in paste_urls.items():
            cached = self.cache.get(url)
            if cached is None:
                outstanding.append(url)
            else:
                self._apply_paste(team, cached)

        if outstanding:
            print(
                f"  {self.cache.hits} pastes cached, fetching {len(outstanding)} new ..."
            )
            for url, body, error in self.client.get_many(
                outstanding, workers=self.max_workers
            ):
                if error is not None:
                    continue
                self.cache.put(url, body)
                self._apply_paste(paste_urls[url], body)

        yield from teams

    def _to_team(self, row: list[str], format_key: str) -> NormalizedTeam | None:
        team_id = _cell(row, COL_TEAM_ID)
        if not team_id:
            return None

        species = [_cell(row, c) for c in COL_SPECIES]
        if not all(species):
            return None
        items = [_cell(row, c) for c in COL_ITEMS]

        return NormalizedTeam(
            source_key=self.key,
            source_team_key=team_id,
            format_key=format_key,
            members=[
                NormalizedMember(species=s, item=i or None) for s, i in zip(species, items)
            ],
            name=_cell(row, COL_DESCRIPTION) or f"VGCPastes {team_id}",
            source_url=_cell(row, COL_POKEPASTE) or _cell(row, COL_SOURCE_LINK) or None,
            published_on=_to_date(_cell(row, COL_DATE)),
            # The sheet records no usage counts, so this stays empty rather than
            # being filled with something that only looks like a popularity.
            popularity=None,
            player_name=_cell(row, COL_PLAYER) or _cell(row, COL_OWNER) or None,
            placement=_cell(row, COL_RANK) or None,
            extra={
                "event": _cell(row, COL_EVENT) or None,
                "author_handle": _cell(row, COL_OWNER) or None,
                "original_post": _cell(row, COL_SOURCE_LINK) or None,
                # Only kept when the sheet marks the replica as still live —
                # a code that has expired is worse than no code, because it
                # looks usable.
                "rental_code": (
                    _cell(row, COL_REPLICA_CODE)
                    if _cell(row, COL_REPLICA_STATUS) == "✔"
                    else None
                ),
                "paste_has_evs": _cell(row, COL_HAS_EVS).lower() == "yes",
            },
        )

    def _apply_paste(self, team: NormalizedTeam, body: bytes) -> bool:
        """Attach moves, abilities and spreads from a fetched Pokepaste."""
        try:
            doc = json.loads(body.decode("utf-8"))
        except Exception:
            return False

        members = parse_team(doc.get("paste") or "")
        if len(members) != len(team.members):
            # Mismatched paste: keep the sheet's species rather than trusting a
            # paste that does not line up with them.
            return False

        # Take the paste's members wholesale rather than merging build fields
        # onto the sheet's rows positionally.
        #
        # The paste lists its six in a different order from the sheet's species
        # columns, so zipping them by position silently attaches every build to
        # the wrong Pokemon. Matching by name is no better: the sheet writes
        # "Charizard-Mega-Y" where the paste writes "Charizard @ Charizardite Y".
        # The paste is one self-consistent document — the exported team itself —
        # so it is used as the whole record and the sheet's columns are treated
        # as the summary of it that they are.
        team.members = members

        if doc.get("notes"):
            team.extra["paste_format"] = doc["notes"]
        team.extra["builds_from_pokepaste"] = True
        return True


def _paste_json_url(raw: str) -> str | None:
    m = re.match(r"https?://pokepast\.es/([0-9a-f]+)", raw.strip())
    return f"https://pokepast.es/{m.group(1)}/json" if m else None


def _assert_layout(header: list[str]) -> None:
    """Fail loudly if the sheet is rearranged, rather than importing nonsense."""
    expected = {COL_TEAM_ID: "team id", COL_POKEPASTE: "pokepaste", COL_PLAYER: "full name"}
    for idx, want in expected.items():
        got = _cell(header, idx).lower()
        if got != want:
            raise RuntimeError(
                f"VGCPastes sheet layout changed: column {idx} is {got!r}, expected {want!r}. "
                "Update the COL_* constants in this file."
            )


def _cell(row: list[str], idx: int) -> str:
    if idx >= len(row):
        return ""
    value = (row[idx] or "").strip()
    return "" if value.lower() in BLANK else value


def _to_date(raw: str):
    """'12 Aug 2026' and a few other shapes the sheet uses."""
    if not raw:
        return None
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None
