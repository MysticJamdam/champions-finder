"""Build the bundled Pokedex dataset used for autocomplete + species normalization.

Source: PokeAPI (https://pokeapi.co) -- a public, free API that explicitly permits
automated consumption. We hit it once here and commit the result to
shared/data/pokedex.json so that neither the API nor the scraper needs network
access at runtime.

Usage:
    python scraper/tools/build_pokedex.py

Output shape (shared/data/pokedex.json):
    {
      "generated_at": "...",
      "source": "pokeapi.co",
      "pokemon": [
        {
          "slug": "urshifu-rapid-strike",
          "name": "Urshifu-Rapid-Strike",
          "base_slug": "urshifu",
          "form_slug": "rapid-strike",
          "dex_no": 892,
          "sprite_id": 10192
        },
        ...
      ]
    }

`sprite_id` indexes into the PokeAPI sprites repo:
    https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/{sprite_id}.png
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
import urllib.request
from datetime import datetime, timezone

API = "https://pokeapi.co/api/v2"
OUT = pathlib.Path(__file__).resolve().parents[2] / "shared" / "data" / "pokedex.json"

# Forms that PokeAPI exposes but that a player never picks when building a team.
#
# The line is between a *build-time choice* and an *in-battle transformation*.
# Aegislash-Blade, Mimikyu-Busted, Palafin-Hero and Morpeko-Hangry are states a
# Pokemon enters mid-battle — you build "Aegislash" and it becomes Blade — so
# they are dropped. Regional forms, Rotom appliances and Floette-Eternal are
# distinct Pokemon you commit to in the team list, so they are kept.
#
# Note `-eternal$` is deliberately absent: Floette-Eternal is Regulation M-B's
# Floette (its signature Light of Ruin appears on 1,837 builds in the corpus)
# and needs its own name and sprite.
COSMETIC_PATTERNS = [
    r"-totem", r"-cap$", r"-cosplay", r"-starter$", r"-belle$", r"-libre$",
    r"-phd$", r"-pop-star$", r"-rock-star$", r"-original$", r"-world$",
    r"-gmax$", r"-eternamax$", r"-battle-bond$", r"-power-construct$",
    r"^pikachu-.+-cap$", r"-sunshine$", r"-busted$", r"-gulping$", r"-gorging$",
    r"-noice$", r"-hangry$", r"-crowned$", r"-ash$",
    r"-meteor$", r"-school$", r"-zen$", r"-galar-zen$", r"-complete$",
    r"-blade$", r"-active$", r"-unbound$", r"-ultra$", r"-dada$",
    r"-hero$", r"-roaming$", r"-terastal$", r"-stellar$", r"-three-segment$",
]
COSMETIC_RE = re.compile("|".join(COSMETIC_PATTERNS))


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "champions-team-finder/0.1 (pokedex build)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def titleize(slug: str) -> str:
    parts = slug.split("-")
    return "-".join(p.capitalize() for p in parts)


def main() -> int:
    print("fetching species list ...", file=sys.stderr)
    species = fetch(f"{API}/pokemon-species?limit=2000")["results"]
    species_slugs = {s["name"] for s in species}
    species_dex = {}
    for s in species:
        species_dex[s["name"]] = int(s["url"].rstrip("/").rsplit("/", 1)[-1])

    print("fetching pokemon (form) list ...", file=sys.stderr)
    forms = fetch(f"{API}/pokemon?limit=3000")["results"]

    # Longest-prefix match resolves "urshifu-rapid-strike" -> "urshifu" while
    # keeping hyphenated species names like "ho-oh" and "porygon-z" intact.
    ordered_species = sorted(species_slugs, key=len, reverse=True)

    def base_of(slug: str) -> str | None:
        if slug in species_slugs:
            return slug
        for cand in ordered_species:
            if slug.startswith(cand + "-"):
                return cand
        return None

    # Collect raw form entries, grouped by their base species.
    by_base: dict[str, list[tuple[str, int]]] = {}
    for f in forms:
        slug = f["name"]
        if COSMETIC_RE.search(slug):
            continue
        base = base_of(slug)
        if base is None:
            continue
        sprite_id = int(f["url"].rstrip("/").rsplit("/", 1)[-1])
        by_base.setdefault(base, []).append((slug, sprite_id))

    # PokeAPI is inconsistent about bare-species entries: `calyrex` and `ogerpon`
    # exist, but `urshifu` and `tornadus` only appear as forms. During team
    # preview the player often cannot tell which form they are looking at, so we
    # guarantee a searchable base-species row for every species and treat the
    # named forms as additional, more specific entries.
    rows: list[dict] = []
    seen: set[str] = set()
    for base, entries in by_base.items():
        dex_no = species_dex[base]
        default_sprite = next((sid for slug, sid in entries if sid == dex_no), min(sid for _, sid in entries))

        rows.append(
            {
                "slug": base,
                "name": titleize(base),
                "base_slug": base,
                "form_slug": None,
                "dex_no": dex_no,
                "sprite_id": default_sprite,
            }
        )
        seen.add(base)

        for slug, sprite_id in entries:
            if slug in seen:
                continue
            seen.add(slug)
            rows.append(
                {
                    "slug": slug,
                    "name": titleize(slug),
                    "base_slug": base,
                    "form_slug": slug[len(base) + 1:],
                    "dex_no": dex_no,
                    "sprite_id": sprite_id,
                }
            )

    rows.sort(key=lambda r: (r["dex_no"], r["form_slug"] is not None, r["sprite_id"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "source": "pokeapi.co",
                "count": len(rows),
                "pokemon": rows,
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"wrote {len(rows)} entries -> {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
