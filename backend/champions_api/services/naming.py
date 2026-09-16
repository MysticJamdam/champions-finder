"""Name normalization shared by the API and the ingestion pipeline.

Resolution is a deliberate ladder, strictest first. Anything that falls off the
bottom is *reported as unresolved*, never guessed at — a silently mis-resolved
species would poison search results in a way the user could not detect.

    1. exact slug            "incineroar"
    2. alias table           "Mega Metagross" -> metagross-mega
    3. form abbreviations    "indeedee-f" -> indeedee-female
    4. squashed match        "in cineroar" / "Mr. Rime" -> "incineroar" / "mrrime"
    5. bounded fuzzy match   "Inceneroar" -> "incineroar"  (ratio >= 0.86)

Stages 1-4 are exact in the sense that matters: they only ever return a
candidate the caller actually named. `resolve_exact` stops there, so a caller
holding two vocabularies can try both on hard evidence before letting either
one guess.
"""

from __future__ import annotations

import difflib
import re

FUZZY_THRESHOLD = 0.86


def slugify(name: str) -> str:
    """'Mega Raichu X' -> 'mega-raichu-x', "King's Rock" -> 'kings-rock'."""
    s = name.strip().lower().replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def squash(name: str) -> str:
    """Collapse to bare alphanumerics: 'Mr. Rime' -> 'mrrime'."""
    return re.sub(r"[^a-z0-9]+", "", name.strip().lower().replace("’", "'").replace("'", ""))


def mega_variants(slug: str) -> list[str]:
    """Map a 'Mega X' / 'Mega X Y' label onto PokeAPI form slugs.

    'mega-metagross'  -> ['metagross-mega']
    'mega-raichu-x'   -> ['raichu-mega-x', 'raichu-x-mega']
    """
    if not slug.startswith("mega-"):
        return []
    rest = slug[len("mega-"):].split("-")
    out = []
    for cut in range(len(rest), 0, -1):
        base = "-".join(rest[:cut])
        suffix = rest[cut:]
        out.append("-".join([base, "mega", *suffix]))
        if suffix:
            out.append("-".join([base, *suffix, "mega"]))
    return out


#: Suffixes sources use for the gendered forms, and what the Pokedex calls them.
#: Limitless writes `indeedee-f`, `basculegion-f`, `meowstic-f`.
GENDER_SUFFIXES = {"f": "female", "m": "male"}


def gender_variants(slug: str) -> list[str]:
    """Expand an abbreviated gender suffix: 'indeedee-f' -> ['indeedee-female'].

    Without this the abbreviation falls through to the fuzzy stage, where
    "indeedee-f" is a 0.94 match for plain "indeedee" — the MALE form, and a
    different sprite at team preview. Fuzzy matching is meant to absorb typos,
    not to quietly discard a form suffix that was spelled correctly.

    Indeedee-F is the seventh most played Pokemon in Regulation M-C, so this is
    not an edge case; Basculegion-F and Meowstic-F have the same shape.
    """
    parts = slug.rsplit("-", 1)
    if len(parts) != 2 or parts[1] not in GENDER_SUFFIXES:
        return []
    return [f"{parts[0]}-{GENDER_SUFFIXES[parts[1]]}"]


class SpeciesResolver:
    """Resolves free-text species names against a fixed candidate set.

    Built from whatever the caller considers legal — in practice the 224
    Regulation M-B Pokemon, so an illegal species resolves to nothing rather
    than to a plausible-looking wrong answer.
    """

    def __init__(self, entries: list[dict]):
        """`entries` need `slug`, plus optional `name` / `display_name` / `aliases`."""
        self.by_slug: dict[str, dict] = {}
        self.by_squash: dict[str, dict] = {}

        for e in entries:
            self.by_slug[e["slug"]] = e
            for label in filter(None, [e["slug"], e.get("name"), e.get("display_name")]):
                self.by_squash.setdefault(squash(label), e)
            for alias in e.get("aliases", []):
                self.by_squash.setdefault(squash(alias), e)

        self._squash_keys = list(self.by_squash)

    def _resolve_plain(self, raw: str) -> dict | None:
        """Stages 1-4: exact slug, mega form, gender form, squashed match."""
        if not raw or not raw.strip():
            return None

        slug = slugify(raw)
        if slug in self.by_slug:
            return self.by_slug[slug]

        for cand in (*mega_variants(slug), *gender_variants(slug)):
            if cand in self.by_slug:
                return self.by_slug[cand]

        return self.by_squash.get(squash(raw))

    def resolve_exact(self, raw: str) -> dict | None:
        """Everything up to, but not including, the fuzzy stage."""
        if not raw or not raw.strip():
            return None

        hit = self._resolve_plain(raw)
        if hit is not None:
            return hit

        # Parenthesised text is ambiguous across sources: in a Showdown paste
        # "Sizzler (Incineroar)" puts the *species* inside the parens, while
        # other sources append a note the species sits outside. Try the inside
        # first, then the outside.
        inner = re.search(r"\(([^)]+)\)", raw)
        if inner:
            hit = self._resolve_plain(inner.group(1))
            if hit is not None:
                return hit
        stripped = re.sub(r"\s*\([^)]*\)", "", raw).strip()
        if stripped and stripped != raw:
            hit = self._resolve_plain(stripped)
            if hit is not None:
                return hit
        return None

    def resolve(self, raw: str) -> dict | None:
        if not raw or not raw.strip():
            return None

        hit = self.resolve_exact(raw)
        if hit is not None:
            return hit

        matches = difflib.get_close_matches(
            squash(raw), self._squash_keys, n=1, cutoff=FUZZY_THRESHOLD
        )
        if matches:
            return self.by_squash[matches[0]]

        return None
