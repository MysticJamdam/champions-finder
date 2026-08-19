"""DEVELOPMENT SAMPLE DATA — NOT REAL TEAMS.

Everything this produces is synthetic. It exists so the UI has something to
render before real ingestion exists, and it is quarantined three ways:

  * written under source key `dev-sample`, flagged `is_sample=True` in the DB
  * `enabled` only when CHAMPIONS_ALLOW_SAMPLE=1 is set
  * removable in one command: `python -m champions_ingest.cli purge dev-sample`

What IS real about it: every species, item and move is legal in the target
format, every move is one the species can actually learn (checked against
PokeAPI learnsets), abilities are real, and stat point spreads obey the 66
total / 32 per stat limits.

What is NOT real: the team compositions, the popularity numbers, the player
names, and the strategic coherence of any given spread. Do not read meaning
into them.
"""

from __future__ import annotations

import json
import os
import pathlib
import random
from collections.abc import Iterator
from datetime import date, timedelta

from ..core.models import SP_PER_STAT_MAX, SP_TOTAL_MAX, NormalizedMember, NormalizedTeam
from .base import Source

ROOT = pathlib.Path(__file__).resolve().parents[3]

STAT_KEY_MAP = {
    "hp": "hp",
    "attack": "atk",
    "defense": "def",
    "special-attack": "spa",
    "special-defense": "spd",
    "speed": "spe",
}

PHYSICAL_ALIGNMENTS = ["Adamant", "Jolly", "Brave", "Impish", "Careful"]
SPECIAL_ALIGNMENTS = ["Modest", "Timid", "Quiet", "Bold", "Calm"]

SAMPLE_PLAYERS = [
    "Sample Player A", "Sample Player B", "Sample Player C",
    "Sample Player D", "Sample Player E", "Sample Player F",
]
SAMPLE_EVENTS = [
    "Sample Regional", "Sample Online Series", "Sample Invitational",
    "Sample Ladder Snapshot",
]


class DevSampleSource(Source):
    key = "dev-sample"
    name = "Development Sample Data (synthetic)"
    url = None
    license_note = "Synthetic data generated locally. Not sourced from anywhere."
    automated_access_allowed = True
    is_sample = True
    enabled = os.environ.get("CHAMPIONS_ALLOW_SAMPLE") == "1"

    def __init__(self, count: int = 60, seed: int = 20260817):
        self.count = int(os.environ.get("CHAMPIONS_SAMPLE_COUNT", count))
        self.seed = seed

    def fetch(self, format_key: str) -> Iterator[NormalizedTeam]:
        fmt_path = ROOT / "shared" / "data" / "formats" / f"{format_key}.json"
        learn_path = ROOT / "shared" / "data" / f"learnsets.{format_key}.json"
        if not learn_path.exists():
            raise SystemExit(
                f"Missing {learn_path}. Run: "
                f"python scraper/tools/build_learnsets.py --format {format_key}"
            )

        fmt = json.loads(fmt_path.read_text(encoding="utf-8"))
        learn = json.loads(learn_path.read_text(encoding="utf-8"))["pokemon"]

        legal_items = [i for i in fmt["legal_items"] if not _is_mega_stone(i)]
        mega_stones = {i for i in fmt["legal_items"] if _is_mega_stone(i)}

        # Only species with enough legal moves make usable sample builds.
        pool = [s for s, d in learn.items() if len(d["moves"]) >= 4 and d["abilities"]]
        pool.sort()

        rng = random.Random(self.seed)
        start = fmt.get("starts_on")
        start_date = date.fromisoformat(start) if start else date(2026, 6, 17)

        seen: set[frozenset] = set()
        emitted = 0
        attempts = 0

        # A handful of species appear far more often than the rest, so that
        # searching a common Pokemon returns many teams and searching a rare one
        # returns few — the shape a real database would have.
        common = rng.sample(pool, k=min(18, len(pool)))

        while emitted < self.count and attempts < self.count * 40:
            attempts += 1
            picks = list(dict.fromkeys(
                rng.choices(common, k=4) + rng.choices(pool, k=4)
            ))[:6]
            if len(picks) < 6:
                continue
            fingerprint = frozenset(picks)
            if fingerprint in seen:
                continue
            seen.add(fingerprint)

            members = [
                _make_member(slug, learn[slug], legal_items, mega_stones, rng)
                for slug in picks
            ]
            emitted += 1
            yield NormalizedTeam(
                source_key=self.key,
                source_team_key=f"sample-{emitted:04d}",
                format_key=format_key,
                members=members,
                name=f"{rng.choice(SAMPLE_EVENTS)} — sample team {emitted}",
                source_url=None,
                published_on=start_date + timedelta(days=rng.randint(0, 55)),
                popularity=rng.randint(3, 900),
                player_name=rng.choice(SAMPLE_PLAYERS),
                placement=rng.choice([None, "Top 4", "Top 8", "Top 16", "1st", "2nd"]),
                extra={"synthetic": True},
            )


def _is_mega_stone(name: str) -> bool:
    n = name.lower()
    if n.endswith(" berry"):
        return False
    stem = n[:-2].strip() if n.endswith((" x", " y")) else n
    return stem.endswith("ite") or stem.endswith("nite")


def _make_member(
    slug: str, data: dict, items: list[str], mega_stones: set[str], rng: random.Random
) -> NormalizedMember:
    moves = rng.sample(data["moves"], k=min(4, len(data["moves"])))
    abilities = data["abilities"] + data.get("hidden_abilities", [])
    stats = {STAT_KEY_MAP[k]: v for k, v in data["base_stats"].items() if k in STAT_KEY_MAP}

    physical = stats.get("atk", 0) >= stats.get("spa", 0)
    alignment = rng.choice(PHYSICAL_ALIGNMENTS if physical else SPECIAL_ALIGNMENTS)

    # A Mega form's held item must be its own stone; anything else would be an
    # illegal build even though both parts are individually legal.
    if "-mega" in slug:
        item = _stone_for(slug, mega_stones) or rng.choice(items)
    else:
        item = rng.choice(items)

    return NormalizedMember(
        species=slug,
        item=item,
        ability=rng.choice(abilities).replace("-", " ").title(),
        stat_alignment=alignment,
        stat_points=_spread(physical, rng),
        moves=[m.replace("-", " ").title() for m in moves],
        extra={"synthetic": True},
    )


def _stone_for(mega_slug: str, stones: set[str]) -> str | None:
    """'metagross-mega' -> 'Metagrossite'; 'raichu-mega-x' -> 'Raichunite X'."""
    parts = mega_slug.split("-")
    base = parts[0]
    suffix = parts[-1].upper() if parts[-1] in ("x", "y") else None
    for stone in stones:
        s = stone.lower()
        if not s.startswith(base[:4]):
            continue
        if suffix and not s.endswith(f" {suffix.lower()}"):
            continue
        if not suffix and s.endswith((" x", " y")):
            continue
        return stone
    return None


def _spread(physical: bool, rng: random.Random) -> dict[str, int]:
    """A legal spread: <=32 per stat, <=66 total."""
    offense = "atk" if physical else "spa"
    spread = {offense: SP_PER_STAT_MAX, "spe": rng.choice([32, 28, 20, 12, 0])}
    remaining = SP_TOTAL_MAX - sum(spread.values())
    for stat in rng.sample(["hp", "def", "spd"], k=3):
        if remaining <= 0:
            break
        take = min(remaining, rng.randint(0, min(SP_PER_STAT_MAX, remaining)))
        spread[stat] = spread.get(stat, 0) + take
        remaining -= take
    return {k: v for k, v in spread.items() if v > 0}
