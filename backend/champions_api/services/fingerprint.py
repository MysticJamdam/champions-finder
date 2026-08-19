"""Canonical team fingerprints.

Two fingerprints, because "the same team" means two different things:

  species_fingerprint  the same six Pokemon, ignoring how they are built.
                       Order-independent, and computed over the EXACT forms:
                       Mega Tyranitar and Tyranitar are different Pokemon and
                       the teams built around them are different teams.

                       Note this is deliberately *not* how search matches. The
                       search index is keyed on base species, because at team
                       preview the Mega has not happened yet — so searching
                       "Tyranitar" finds both, and they come back as two
                       clearly distinct results rather than one merged row.

  build_fingerprint    the same six Pokemon built the same way. Includes item,
                       ability, stat alignment, stat points and moves.

The same team published on three sites shares a species_fingerprint but keeps
three separate rows, because each carries its own popularity figure and URL.
Two teams sharing all six species but playing completely differently are
separated by build_fingerprint.
"""

from __future__ import annotations

import hashlib
import json


def _sha(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def species_fingerprint(form_slugs: list[str]) -> str:
    """Order-independent over the six species, form-exact."""
    return _sha("|".join(sorted(form_slugs)))


def slot_signature(m: dict) -> str:
    """One slot's build, excluding its stat spread."""
    return json.dumps(
        {
            "species": m.get("species_slug"),
            "item": m.get("item_slug"),
            "ability": (m.get("ability") or "").strip().lower() or None,
            "alignment": (m.get("stat_alignment") or "").strip().lower() or None,
            "moves": sorted(m.get("move_slugs") or []),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def loadout_fingerprint(members: list[dict]) -> str:
    """The same six built the same way, ignoring stat spreads.

    Exists to bridge sources that publish different amounts of detail. The
    Limitless API gives species, item, ability, nature and moves but no spread;
    VGCPastes gives all of it. Two teams agreeing on everything *except* the
    spread are almost always the same list — measured on the live corpus, 638 of
    641 such loadouts carry exactly one spread — so this key can carry a spread
    across from the source that has one.

    It is a reference key, never a merge key: a borrowed spread is attributed to
    the list it came from and never written onto the team that lacks one.
    """
    return _sha("||".join(sorted(slot_signature(m) for m in members)))


def build_fingerprint(members: list[dict]) -> str:
    """Order-independent over per-slot build detail.

    Each member dict: species_slug, item_slug, ability, stat_alignment,
    stat_points, move_slugs.
    """
    canonical = sorted(
        json.dumps(
            {
                "species": m.get("species_slug"),
                "item": m.get("item_slug"),
                "ability": (m.get("ability") or "").strip().lower() or None,
                "alignment": (m.get("stat_alignment") or "").strip().lower() or None,
                "sp": {k: v for k, v in sorted((m.get("stat_points") or {}).items()) if v},
                "moves": sorted(m.get("move_slugs") or []),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        for m in members
    )
    return _sha("||".join(canonical))
