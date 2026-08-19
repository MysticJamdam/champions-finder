"""Limitless VGC tournament results, via the Limitless public API.

Access basis (checked 2026-08-15):
  * limitlessvgc.com/robots.txt is "User-agent: * / Disallow:" — nothing barred.
  * Limitless publishes a developer API (docs.limitlesstcg.com/developer.html)
    and states no API key is required for standard use.
  * The API advertises its own limit via RateLimit headers: 50 requests per
    5 minutes, with the remaining budget reported on every response. That
    budget is tracked and honoured by PoliteClient rather than approximated
    with a fixed sleep.

This uses the documented JSON API rather than scraping rendered pages, which is
both politer and far more stable.

Endpoints used:
    GET /api/tournaments?game=VGC&limit=N     -> list, each with a `format` field
    GET /api/tournaments/{id}/standings       -> players, each with a `decklist`

What this data does and does not contain: decklists carry species, item,
ability, nature and moves, but NO stat points. Builds are therefore ingested
without a spread, rather than with a fabricated one.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from ..core.cache import DocumentCache
from ..core.models import NormalizedMember, NormalizedTeam
from .base import HttpSource

API = "https://play.limitlesstcg.com/api"

# The API advertises "50-in-5min" and reports the remaining budget in a
# RateLimit header on every response, so PoliteClient tracks it and only slows
# down as the window is used up. A run of a dozen tournaments never comes close
# to the limit and completes in seconds; a much larger run throttles itself.
#
# Spacing every request 6.5s apart to *guarantee* staying under the limit would
# be honouring the number while ignoring what the server actually says.
REQUEST_DELAY = 0.2
#: A handful of concurrent connections, the same as a browser opening a page.
MAX_WORKERS = 6
#: Listing pagination. `page`, not `offset` — offset is ignored by the API.
PAGE_SIZE = 500
MAX_LISTING_PAGES = 10
#: Standings older than this are treated as final and cached.
SETTLED_AFTER_DAYS = 2


class LimitlessVgcSource(HttpSource):
    key = "limitless-vgc"
    name = "Limitless VGC"
    url = "https://limitlessvgc.com/"
    license_note = (
        "Public JSON API, no key required for standard use. robots.txt permits all. "
        "Rate limit of 50 requests per 5 minutes is advertised in RateLimit response "
        "headers and tracked per host. Team data belongs to the players and "
        "Limitless; this stores it with attribution and a link back to the source."
    )
    automated_access_allowed = True
    request_delay_seconds = REQUEST_DELAY
    max_workers = MAX_WORKERS
    enabled = True

    def __init__(self, max_tournaments: int | None = None):
        super().__init__()
        self.cache = DocumentCache("limitless-standings")
        # 0 or unset means every tournament in the format.
        raw = max_tournaments if max_tournaments is not None else os.environ.get(
            "LIMITLESS_MAX_TOURNAMENTS", 0
        )
        self.max_tournaments = int(raw) or None

    def _list_tournaments(self, wanted: str) -> list[dict]:
        """Walk the paginated listing until it stops yielding new entries.

        The listing is ordered newest-first and mixes formats, so pages are
        pulled until one contains nothing new for the format we want — several
        pages back, a regulation simply has no more events.
        """
        found: dict[str, dict] = {}
        for page in range(1, MAX_LISTING_PAGES + 1):
            rows = json.loads(
                self.client.get_text(f"{API}/tournaments?game=VGC&limit={PAGE_SIZE}&page={page}")
            )
            if not rows:
                break
            new = [
                t
                for t in rows
                if (t.get("format") or "").upper() == wanted
                and t.get("id")
                and t["id"] not in found
            ]
            for t in new:
                found[t["id"]] = t
            if len(rows) < PAGE_SIZE or not new:
                break
        return list(found.values())

    def fetch(self, format_key: str) -> Iterator[NormalizedTeam]:
        wanted = _format_code(format_key)
        if wanted is None:
            return

        tournaments = self._list_tournaments(wanted)
        tournaments.sort(key=lambda t: t.get("date") or "", reverse=True)
        if self.max_tournaments:
            tournaments = tournaments[: self.max_tournaments]
        print(f"  {len(tournaments)} {wanted} tournaments to fetch")

        by_id = {t["id"]: t for t in tournaments if t.get("id")}
        urls = {f"{API}/tournaments/{tid}/standings": tid for tid in by_id}

        # A finished tournament's standings never change, so they are cached.
        # Recent events are excluded from the cache: results can still be
        # corrected while an event is wrapping up, and a stale top cut is worse
        # than a re-fetch.
        cutoff = datetime.now(timezone.utc) - timedelta(days=SETTLED_AFTER_DAYS)
        outstanding = []
        for url, tid in urls.items():
            played = _to_datetime(by_id[tid].get("date"))
            settled = played is not None and played < cutoff
            cached = self.cache.get(url) if settled else None
            if cached is None:
                outstanding.append((url, settled))
            else:
                yield from self._entries(cached, by_id[tid], tid, format_key)

        if outstanding:
            print(
                f"  {self.cache.hits} tournaments cached, fetching {len(outstanding)} ...",
                flush=True,
            )

        settled_by_url = dict(outstanding)
        # Fetched concurrently; PoliteClient still spaces them and backs off as
        # the advertised budget runs down.
        for url, body, error in self.client.get_many([u for u, _ in outstanding]):
            tid = urls[url]
            if error is not None:  # one dead tournament must not kill the run
                print(f"  !! {tid}: {error}")
                continue
            if settled_by_url.get(url):
                self.cache.put(url, body)
            yield from self._entries(body, by_id[tid], tid, format_key)

    def _entries(self, body: bytes, tournament: dict, tid: str, format_key: str):
        try:
            standings = json.loads(body.decode("utf-8"))
        except Exception as exc:
            print(f"  !! {tid}: {exc}")
            return
        for entry in standings:
            team = self._to_team(entry, tournament, tid, tournament.get("date"), format_key)
            if team is not None:
                yield team

    def _to_team(self, entry, tournament, tid, played, format_key) -> NormalizedTeam | None:
        decklist = entry.get("decklist")
        if not decklist:
            return None

        player_slug = entry.get("player") or entry.get("name") or "unknown"
        placing = entry.get("placing")
        record = entry.get("record") or {}

        return NormalizedTeam(
            source_key=self.key,
            # Stable across re-runs: one entry per player per tournament.
            source_team_key=f"{tid}:{player_slug}",
            format_key=format_key,
            members=[_to_member(m) for m in decklist],
            name=f"{tournament.get('name', 'Tournament')} — {entry.get('name') or player_slug}",
            # Deep link to THIS player's list, not to the tournament.
            #
            # A big event contributes thousands of teams, so a tournament-level
            # link makes every one of them point at the same page — technically
            # correct and useless, since the thing being cited is one player's
            # six. The player page names them in its title, which is how this
            # was verified: a 200 alone proved nothing here, and an earlier
            # host (limitlessvgc.com) returned 200 while rendering an
            # unrelated event.
            source_url=f"https://play.limitlesstcg.com/tournament/{tid}/player/{player_slug}",
            published_on=_to_date(played),
            # Deliberately None. Limitless reports placements, not usage counts,
            # and inventing a popularity figure would make the column a lie.
            popularity=None,
            player_name=entry.get("name") or player_slug,
            placement=_placement(placing),
            extra={
                "tournament_id": tid,
                "tournament_players": tournament.get("players"),
                "country": entry.get("country"),
                "record": record,
            },
        )


def _to_member(mon: dict) -> NormalizedMember:
    extra: dict = {}
    # Champions has no Tera; the API confirms this by returning null. If a
    # non-null ever appears, keep it visible rather than dropping it.
    if mon.get("tera"):
        extra["unmodelled_tera_type"] = mon["tera"]

    return NormalizedMember(
        species=mon.get("id") or mon.get("name") or "",
        item=mon.get("item") or None,
        ability=mon.get("ability") or None,
        stat_alignment=mon.get("nature") or None,
        # Not supplied by this API. Left empty rather than invented.
        stat_points=None,
        moves=[a for a in (mon.get("attacks") or []) if a],
        extra=extra,
    )


#: our format keys -> the code Limitless puts in a tournament's `format` field.
#: Explicit rather than derived: only these are confirmed against live data.
FORMAT_CODES = {"reg-mb": "M-B", "reg-ma": "M-A"}


def _format_code(format_key: str) -> str | None:
    return FORMAT_CODES.get(format_key)


def _to_datetime(raw: str | None):
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def _to_date(raw: str | None):
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _placement(placing) -> str | None:
    if placing in (None, 0):
        return None
    try:
        n = int(placing)
    except (TypeError, ValueError):
        return str(placing)
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"
