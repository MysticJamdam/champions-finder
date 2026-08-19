"""Unit tests for the parts that would silently corrupt data if wrong.

No database required. The DB-backed search is covered in test_search.py.
"""

from __future__ import annotations

import pytest
from champions_api.services.naming import SpeciesResolver, mega_variants, slugify, squash
from champions_ingest.core.models import (
    SP_PER_STAT_MAX,
    SP_TOTAL_MAX,
    NormalizedMember,
    NormalizedTeam,
    evs_to_stat_points,
)
from champions_ingest.dedup.fingerprint import build_fingerprint, species_fingerprint
from champions_ingest.parsers.showdown_paste import (
    looks_like_stat_points,
    parse_member,
    parse_team,
)

POOL = [
    {"slug": "incineroar", "name": "Incineroar", "display_name": "Incineroar"},
    {"slug": "metagross", "name": "Metagross", "display_name": "Metagross"},
    {"slug": "metagross-mega", "name": "Metagross-Mega", "display_name": "Mega Metagross"},
    {"slug": "raichu-mega-x", "name": "Raichu-Mega-X", "display_name": "Mega Raichu X"},
    {"slug": "mr-rime", "name": "Mr-Rime", "display_name": "Mr-Rime"},
    {"slug": "kommo-o", "name": "Kommo-O", "display_name": "Kommo-O"},
    {"slug": "farigiraf", "name": "Farigiraf", "display_name": "Farigiraf"},
]


@pytest.fixture
def resolver() -> SpeciesResolver:
    return SpeciesResolver(POOL)


class TestSpeciesResolution:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("Incineroar", "incineroar"),
            ("incineroar", "incineroar"),
            # the brief's own examples
            ("Inceneroar", "incineroar"),
            ("in cineroar", "incineroar"),
            ("INCINEROAR", "incineroar"),
            # 'Mega X' labels map onto PokeAPI's 'x-mega' form slugs
            ("Mega Metagross", "metagross-mega"),
            ("Metagross-Mega", "metagross-mega"),
            ("Mega Raichu X", "raichu-mega-x"),
            # punctuation differences between sources
            ("Mr. Rime", "mr-rime"),
            ("mr rime", "mr-rime"),
            ("Kommo O", "kommo-o"),
            ("Kommo-o", "kommo-o"),
            # nickname in parentheses, Showdown style
            ("Sizzler (Incineroar)", "incineroar"),
        ],
    )
    def test_resolves(self, resolver, raw, expected):
        hit = resolver.resolve(raw)
        assert hit is not None, f"failed to resolve {raw!r}"
        assert hit["slug"] == expected

    @pytest.mark.parametrize("raw", ["", "   ", "Pikachuuuuuuuuu", "Rillaboom", "asdfghjkl"])
    def test_rejects_rather_than_guesses(self, resolver, raw):
        """Anything not clearly in the pool must resolve to None.

        Rillaboom is a real Pokemon but is NOT legal in Regulation M-B, so it
        must not fuzzy-match onto something that is.
        """
        assert resolver.resolve(raw) is None

    def test_base_and_mega_stay_distinct(self, resolver):
        assert resolver.resolve("Metagross")["slug"] == "metagross"
        assert resolver.resolve("Mega Metagross")["slug"] == "metagross-mega"


def test_slugify_and_squash():
    assert slugify("Mega Raichu X") == "mega-raichu-x"
    assert slugify("King's Rock") == "kings-rock"
    assert squash("Mr. Rime") == "mrrime"
    assert squash("in cineroar") == "incineroar"


def test_mega_variants():
    assert "metagross-mega" in mega_variants("mega-metagross")
    assert "raichu-mega-x" in mega_variants("mega-raichu-x")
    assert mega_variants("incineroar") == []


class TestFingerprints:
    SIX = ["incineroar", "gholdengo", "archaludon", "pelipper", "farigiraf", "metagross"]

    def test_species_fingerprint_ignores_order(self):
        assert species_fingerprint(self.SIX) == species_fingerprint(list(reversed(self.SIX)))

    def test_different_species_differ(self):
        other = [*self.SIX[:-1], "whimsicott"]
        assert species_fingerprint(self.SIX) != species_fingerprint(other)

    def test_mega_is_a_different_composition(self):
        """A Mega Tyranitar team is not the same team as a Scarf Tyranitar team.

        Composition identity is form-exact, which is what keeps the two from
        collapsing into one result row. Search matching is separately keyed on
        base species, because at team preview the Mega has not happened yet.
        """
        scarf = ["tyranitar", *self.SIX[1:]]
        mega = ["tyranitar-mega", *self.SIX[1:]]
        assert species_fingerprint(scarf) != species_fingerprint(mega)

    def _member(self, slug, item="sitrus-berry", moves=("protect",)):
        return {
            "species_slug": slug,
            "item_slug": item,
            "ability": "Intimidate",
            "stat_alignment": "Careful",
            "stat_points": {"hp": 32},
            "move_slugs": list(moves),
        }

    def test_build_fingerprint_ignores_slot_order(self):
        a = [self._member("incineroar"), self._member("pelipper")]
        assert build_fingerprint(a) == build_fingerprint(list(reversed(a)))

    def test_same_six_different_builds_differ(self):
        """The whole point of having two fingerprints."""
        a = [self._member("incineroar", item="sitrus-berry")]
        b = [self._member("incineroar", item="choice-scarf")]
        assert build_fingerprint(a) != build_fingerprint(b)

    def test_move_order_does_not_matter(self):
        a = [self._member("incineroar", moves=("fake-out", "knock-off"))]
        b = [self._member("incineroar", moves=("knock-off", "fake-out"))]
        assert build_fingerprint(a) == build_fingerprint(b)


class TestStatPointDetection:
    """The discriminator between a stat point spread and a legacy EV spread."""

    @pytest.mark.parametrize(
        "spread,is_sp",
        [
            ({"hp": 20, "def": 32, "spa": 10, "spe": 4}, True),   # sums to 66
            ({"hp": 28, "def": 26, "spd": 12}, True),             # sums to 66
            ({"hp": 32, "spe": 32}, True),                        # both at cap
            ({"hp": 4, "atk": 252, "spe": 252}, False),           # classic EVs
            ({"hp": 252, "spd": 252}, False),                     # over total
            ({"atk": 36}, False),                                 # over per-stat cap
        ],
    )
    def test_detection(self, spread, is_sp):
        assert looks_like_stat_points(spread) is is_sp


class TestStatPoints:
    def test_ev_conversion(self):
        """1 SP = 8 EVs, rounded down."""
        assert evs_to_stat_points({"hp": 252, "atk": 4, "spd": 252}) == {"hp": 31, "spd": 31}

    def test_valid_spread_passes(self):
        t = _team([NormalizedMember(species="incineroar", stat_points={"hp": 32, "spd": 32})])
        assert not [p for p in t.validate() if "stat" in p]

    def test_over_per_stat_cap_reported(self):
        t = _team([NormalizedMember(species="incineroar", stat_points={"hp": SP_PER_STAT_MAX + 1})])
        assert any("outside 0-32" in p for p in t.validate())

    def test_over_total_reported(self):
        t = _team(
            [NormalizedMember(species="incineroar", stat_points={"hp": 32, "atk": 32, "def": 32})]
        )
        assert any(f"exceeds {SP_TOTAL_MAX}" in p for p in t.validate())


class TestPasteParser:
    PASTE = """Incineroar @ Sitrus Berry
Ability: Intimidate
SP: 32 HP / 4 Atk / 30 SpD
Careful Nature
- Fake Out
- Knock Off
- Parting Shot
- Will-O-Wisp"""

    def test_parses_core_fields(self):
        m = parse_member(self.PASTE)
        assert m.species == "Incineroar"
        assert m.item == "Sitrus Berry"
        assert m.ability == "Intimidate"
        assert m.stat_alignment == "Careful"
        assert m.stat_points == {"hp": 32, "atk": 4, "spd": 30}
        assert m.moves == ["Fake Out", "Knock Off", "Parting Shot", "Will-O-Wisp"]

    def test_champions_absent_mechanics_are_preserved_not_modelled(self):
        """Tera and IVs do not exist in Champions.

        A source supplying them must not have that data silently dropped, but it
        must also never reach a modelled column.
        """
        m = parse_member("Incineroar @ Sitrus Berry\nTera Type: Grass\nIVs: 0 Spe")
        assert m.extra["unmodelled_tera_type"] == "Grass"
        assert m.extra["unmodelled_ivs"] == "0 Spe"

    def test_legacy_evs_are_converted_and_recorded(self):
        m = parse_member("Incineroar @ Sitrus Berry\nEVs: 252 HP / 252 SpD")
        assert m.stat_points == {"hp": 31, "spd": 31}
        assert m.extra["converted_from_evs"] == {"hp": 252, "spd": 252}

    def test_champions_spread_mislabelled_as_evs_is_not_converted(self):
        """Pokepaste writes `EVs:` even when the values are stat points.

        Real example from a published Champions team. Dividing this by 8 would
        turn a 32 SpA investment into 4 and silently destroy the spread.
        """
        m = parse_member(
            "Charizard (M) @ Charizardite Y\n"
            "Ability: Blaze\nLevel: 50\n"
            "EVs: 20 HP / 32 Def / 10 SpA / 4 Spe\nBold Nature"
        )
        assert m.stat_points == {"hp": 20, "def": 32, "spa": 10, "spe": 4}
        assert sum(m.stat_points.values()) == SP_TOTAL_MAX
        assert "converted_from_evs" not in m.extra

    def test_nickname_and_gender(self):
        m = parse_member("Sizzler (Incineroar) (M) @ Sitrus Berry")
        assert m.species == "Incineroar"
        assert m.extra["nickname"] == "Sizzler"
        assert m.item == "Sitrus Berry"

    def test_multi_member_split(self):
        members = parse_team(f"{self.PASTE}\n\n{self.PASTE}")
        assert len(members) == 2


def _team(members: list[NormalizedMember]) -> NormalizedTeam:
    return NormalizedTeam(
        source_key="t", source_team_key="t1", format_key="reg-mb", members=members
    )
