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
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from champions_api.formats import known_keys, source_config, window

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

    def _list_tournaments(self, format_key: str) -> list[dict]:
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
                if t.get("id") and t["id"] not in found and _belongs(t, format_key)
            ]
            for t in new:
                found[t["id"]] = t
            if len(rows) < PAGE_SIZE or not new:
                break
        return list(found.values())

    def fetch(self, format_key: str) -> Iterator[NormalizedTeam]:
        if _format_code(format_key) is None:
            return

        tournaments = self._list_tournaments(format_key)
        tournaments.sort(key=lambda t: t.get("date") or "", reverse=True)
        if self.max_tournaments:
            tournaments = tournaments[: self.max_tournaments]
        by_name = sum(1 for t in tournaments if not _code_matches(t, format_key))
        print(f"  {len(tournaments)} {format_key} tournaments to fetch", end="")
        print(f" ({by_name} of them identified by name, not by the API's format field)"
              if by_name else "")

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


#: The code Limitless puts in a tournament's `format` field, read from each
#: regulation's own definition rather than listed here. A source adapter that
#: carries its own list of regulations is a second place for them to be wrong,
#: and this one used to offer `reg-ma` — which has no definition at all, so
#: ingesting it would have listed tournaments and then failed at the database.
#:
#: M-C's code is recorded for the day Limitless adopts it. As of 2026-09-16, a
#: week into the regulation, it has not: all 45 Regulation M-C events on the
#: site are filed under either "M-B" or "CUSTOM". See _belongs.
def _format_code(format_key: str) -> str | None:
    return source_config(format_key, "limitless-vgc").get("format_code")


def _code_matches(tournament: dict, format_key: str) -> bool:
    return (tournament.get("format") or "").upper() == _format_code(format_key)


#: "Reg M-C", "Champions-MC", "REG MC BO3", "champions M/C #1" — but not the
#: "mc" inside "Smackdown". The regulation letter is matched only as a
#: standalone token, with any single separator or none between the two letters:
#: organisers write the same regulation four different ways, and an event whose
#: only mistake is a slash should not end up in the previous regulation.
def _declares(code: str) -> re.Pattern:
    a, b = code.lower().split("-")
    return re.compile(rf"(?<![a-z0-9]){a}\W?{b}(?![a-z0-9])", re.I)


#: Built from every regulation that has a definition, so the next one is matched
#: by name the day its format file lands.
_DECLARES = {
    key: _declares(code) for key in known_keys() if (code := _format_code(key))
}


def _belongs(tournament: dict, format_key: str) -> bool:
    """Does this tournament belong to this regulation?

    The API's `format` field is the obvious answer and usually the right one,
    but it is not evidence of much at a regulation changeover. A week into M-C,
    Limitless has created no M-C code, so organisers file M-C events under
    whatever the dropdown still offers: "r/VGC Regulation M-C Kickoff Cup"
    (165 players) is filed as M-B, "Tenki's Cart Weekly #117 - Reg M-C" as
    CUSTOM. Reading the field alone finds zero M-C events — all 44 in the
    current corpus were matched by name — and quietly files several hundred
    M-C teams as M-B.

    So the name is read too, and believed over the field when the two disagree:
    an organiser who types "Reg M-C" in the title of an event held during M-C
    is stating the regulation, while the field may only mean they did not
    change a dropdown. The date window keeps that from over-reaching — an
    August event called "Road to M-C" is not an M-C event.

    What this deliberately does NOT do is reassign an event on the strength of
    its date alone. An event held during M-C, filed as M-B, with a name that
    says nothing, stays in M-B: there is no evidence either way, and guessing
    from the calendar would move events that really were M-B side events. Those
    are the only teams this can still misfile, and only until Limitless adds
    the code.
    """
    claimed = _declared_format(tournament)
    if claimed is not None:
        return claimed == format_key
    return _code_matches(tournament, format_key)


def _declared_format(tournament: dict) -> str | None:
    """The regulation the organiser named in the title, if they named one.

    Only counts inside that regulation's own dates, which is what separates a
    Regulation M-C event from an M-B event called "Road to M-C" held in August.
    """
    played = _to_date(tournament.get("date"))
    name = tournament.get("name") or ""
    if played is None or not name:
        return None
    for key, rx in _DECLARES.items():
        starts, ends = window(key)
        if starts and ends and starts <= played <= ends and rx.search(name):
            return key
    return None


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
