"""Fetch abilities + learnsets for the format's legal Pokemon, from PokeAPI.

Used only to generate *legal* development sample data. Without this, sample
teams would carry moves the species cannot learn, which makes the UI misleading
to look at while developing.

    python scraper/tools/build_learnsets.py --format reg-mc

Output: shared/data/learnsets.reg-mb.json
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time
import urllib.request

from champions_api.formats import current_key

API = "https://pokeapi.co/api/v2"
ROOT = pathlib.Path(__file__).resolve().parents[2]


def slugify(name: str) -> str:
    s = name.strip().lower().replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "champions-team-finder/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default=current_key())
    args = ap.parse_args()

    dex = json.loads((ROOT / "shared" / "data" / "pokedex.json").read_text(encoding="utf-8"))
    fmt = json.loads(
        (ROOT / "shared" / "data" / "formats" / f"{args.format}.json").read_text(encoding="utf-8")
    )

    by_slug = {r["slug"]: r for r in dex["pokemon"]}
    by_squash = {re.sub(r"[^a-z0-9]", "", r["slug"]): r for r in dex["pokemon"]}
    legal_moves = {slugify(m) for m in fmt["legal_moves"]}

    def resolve(name: str) -> dict | None:
        s = slugify(name)
        if s in by_slug:
            return by_slug[s]
        if s.startswith("mega-"):
            rest = s[5:].split("-")
            for cut in range(len(rest), 0, -1):
                cand = "-".join([*rest[:cut], "mega", *rest[cut:]])
                if cand in by_slug:
                    return by_slug[cand]
        return by_squash.get(re.sub(r"[^a-z0-9]", "", s))

    out: dict[str, dict] = {}
    names = fmt["legal_pokemon"]
    for i, raw in enumerate(names, start=1):
        entry = resolve(raw)
        if entry is None:
            print(f"  !! unresolved {raw}", file=sys.stderr)
            continue
        slug = entry["slug"]
        if slug in out:
            continue
        # Fetch by numeric id, not slug: the Pokedex synthesizes a base-species
        # row for species PokeAPI only exposes as forms (there is no bare
        # `lycanroc`, only `lycanroc-midday`). `sprite_id` is the PokeAPI id.
        try:
            data = fetch(f"{API}/pokemon/{entry['sprite_id']}")
        except Exception as exc:
            print(f"  !! {slug} (id={entry['sprite_id']}): {exc}", file=sys.stderr)
            continue

        moves = sorted(
            {
                m["move"]["name"]
                for m in data["moves"]
                if m["move"]["name"] in legal_moves
            }
        )
        abilities = [a["ability"]["name"] for a in data["abilities"] if not a["is_hidden"]]
        hidden = [a["ability"]["name"] for a in data["abilities"] if a["is_hidden"]]

        out[slug] = {
            "display": raw,
            "abilities": abilities,
            "hidden_abilities": hidden,
            "moves": moves,
            "base_stats": {s["stat"]["name"]: s["base_stat"] for s in data["stats"]},
        }
        if i % 25 == 0:
            print(f"  {i}/{len(names)} ...", file=sys.stderr)
        time.sleep(0.05)

    dest = ROOT / "shared" / "data" / f"learnsets.{args.format}.json"
    dest.write_text(json.dumps({"format": args.format, "pokemon": out}, indent=0), encoding="utf-8")
    print(f"wrote {len(out)} learnsets -> {dest}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
