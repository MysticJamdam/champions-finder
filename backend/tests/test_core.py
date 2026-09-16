"""Unit tests for the parts that would silently corrupt data if wrong.

No database required. The DB-backed search is covered in test_search.py.
"""

from __future__ import annotations

import json
import pathlib

import pytest
from champions_api.seeds.load_reference import _is_mega_stone
from champions_api.services.naming import (
    SpeciesResolver,
    gender_variants,
    mega_variants,
    slugify,
    squash,
)
from champions_ingest.core.models import (
    SP_PER_STAT_MAX,
    SP_TOTAL_MAX,
    NormalizedMember,
    NormalizedTeam,
    evs_to_stat_points,
)
from champions_ingest.dedup.fingerprint import build_fingerprint, species_fingerprint
from champions_api.formats import known_keys
from champions_ingest.sources.limitless_vgc import _belongs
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
    {"slug": "indeedee", "name": "Indeedee", "display_name": "Indeedee"},
    {"slug": "indeedee-female", "name": "Indeedee-Female", "display_name": "Indeedee-Female"},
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
            # Limitless abbreviates the gendered forms
            ("indeedee-f", "indeedee-female"),
            ("Indeedee-F", "indeedee-female"),
        ],
    )
    def test_resolves(self, resolver, raw, expected):
        hit = resolver.resolve(raw)
        assert hit is not None, f"failed to resolve {raw!r}"
        assert hit["slug"] == expected

    @pytest.mark.parametrize("raw", ["", "   ", "Pikachuuuuuuuuu", "Flutter Mane", "asdfghjkl"])
    def test_rejects_rather_than_guesses(self, resolver, raw):
        """Anything not clearly in the pool must resolve to None.

        Flutter Mane is a real Pokemon that no Champions regulation has made
        legal, so it must not fuzzy-match onto something that is.
        """
        assert resolver.resolve(raw) is None

    def test_base_and_mega_stay_distinct(self, resolver):
        assert resolver.resolve("Metagross")["slug"] == "metagross"
        assert resolver.resolve("Mega Metagross")["slug"] == "metagross-mega"

    def test_gendered_form_is_not_absorbed_by_its_base(self, resolver):
        """"indeedee-f" is a 0.94 fuzzy match for "indeedee" — the MALE form.

        Indeedee-F is one of the most played Pokemon in Regulation M-C and a
        different sprite at team preview, so losing the suffix to the fuzzy
        stage would put the wrong Pokemon on hundreds of teams.
        """
        assert resolver.resolve("indeedee-f")["slug"] == "indeedee-female"
        assert resolver.resolve("indeedee")["slug"] == "indeedee"

    def test_resolve_exact_does_not_guess(self, resolver):
        """The stage that lets a caller try a second vocabulary before fuzzing."""
        assert resolver.resolve_exact("Incineroar")["slug"] == "incineroar"
        assert resolver.resolve_exact("Sizzler (Incineroar)")["slug"] == "incineroar"
        assert resolver.resolve_exact("Inceneroar") is None
        assert resolver.resolve("Inceneroar")["slug"] == "incineroar"


def test_slugify_and_squash():
    assert slugify("Mega Raichu X") == "mega-raichu-x"
    assert slugify("King's Rock") == "kings-rock"
    assert squash("Mr. Rime") == "mrrime"
    assert squash("in cineroar") == "incineroar"


def test_mega_variants():
    assert "metagross-mega" in mega_variants("mega-metagross")
    assert "raichu-mega-x" in mega_variants("mega-raichu-x")
    assert mega_variants("incineroar") == []


def test_gender_variants():
    assert gender_variants("indeedee-f") == ["indeedee-female"]
    assert gender_variants("meowstic-m") == ["meowstic-male"]
    assert gender_variants("incineroar") == []
    # "-o" is not a gender suffix, and Kommo-o must not become "kommo-male".
    assert gender_variants("kommo-o") == []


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


class TestMegaStoneLettering:
    """Regulation M-C put a second stone on three species that already had one.

    Absolite and Absolite Z are different stones producing different Pokemon.
    A stone that is not recognised as a stone is never linked to a Mega at all,
    and a stone whose letter is not read is linked to the wrong one — either
    way every team holding it is mislabelled.
    """

    @pytest.mark.parametrize(
        "name", ["Absolite", "Absolite Z", "Charizardite X", "Raichunite Y", "Salamencite"]
    )
    def test_stones_are_recognised(self, name):
        assert _is_mega_stone(name)

    @pytest.mark.parametrize("name", ["Sitrus Berry", "Leek", "Rocky Helmet", "White Herb"])
    def test_non_stones_are_not(self, name):
        assert not _is_mega_stone(name)

    def test_lettered_stones_reach_different_megas(self):
        """The whole point of reading the letter."""
        pokedex = json.loads(
            (pathlib.Path(__file__).resolve().parents[2] / "shared/data/pokedex.json")
            .read_text(encoding="utf-8")
        )
        slugs = {p["slug"] for p in pokedex["pokemon"]}
        for base in ("absol", "garchomp", "lucario"):
            assert f"{base}-mega" in slugs and f"{base}-mega-z" in slugs


class TestLimitlessFormatRouting:
    """Which regulation a Limitless tournament belongs to.

    Two days into Regulation M-C, Limitless had not created an M-C format code:
    every M-C event was filed under M-B or CUSTOM, so reading the field alone
    both finds no M-C events and files M-C teams as M-B.
    """

    def _t(self, fmt, name, day):
        return {"id": "x", "format": fmt, "name": name, "date": f"{day}T12:00:00.000Z"}

    def test_name_beats_a_stale_format_field(self):
        t = self._t("M-B", "r/VGC Regulation M-C Kickoff Cup", "2026-09-09")
        assert _belongs(t, "reg-mc")
        assert not _belongs(t, "reg-mb")

    @pytest.mark.parametrize(
        "name",
        [
            "Tenki's Cart Weekly #117 - Reg M-C",
            "BPL MC KICKOFF TOURNAMENT",
            "Sitrus-Series|Champions-MC|$50 to First|#75",
            "WARTORTLE WEDNESDAYS #65 REG M-C BO3 OTS",
        ],
    )
    def test_custom_events_that_name_the_regulation(self, name):
        assert _belongs(self._t("CUSTOM", name, "2026-09-10"), "reg-mc")

    @pytest.mark.parametrize(
        "name",
        [
            "GRAVEMINE CIRCUT #01 (M-C)",
            "Circuito VGC #7 REG MC | Z2 Gaming",
            "VGC Trainer School; champions M/C #1",
        ],
    )
    def test_organisers_spell_the_regulation_four_ways(self, name):
        """M-C, MC and M/C all appear in real titles for the same regulation.

        The slash cost 13 teams: the event was filed as M-B by a stale dropdown
        and its title was the only evidence, so a separator the matcher did not
        know put a Regulation M-C event into the M-B corpus.
        """
        assert _belongs(self._t("CUSTOM", name, "2026-09-13"), "reg-mc")

    def test_a_previous_regulation_side_event_is_left_alone(self):
        """"VGC UU Regulation M-B Weekly #6", held during M-C, is still M-B.

        Real events, and the reason a regulation is not decided by the calendar:
        both were held after M-B ended and both really were M-B.
        """
        for name in ("VGC UU Regulation M-B Weekly #6", "IV Clash - Reg. M-B"):
            t = self._t("M-B", name, "2026-09-12")
            assert _belongs(t, "reg-mb")
            assert not _belongs(t, "reg-mc")

    def test_the_letter_is_a_token_not_a_substring(self):
        """"Smackdown" contains "mc". It is not a Regulation M-C declaration."""
        t = self._t("CUSTOM", "Pokepal Smackdown #157", "2026-09-10")
        assert not _belongs(t, "reg-mc")

    def test_an_unnamed_event_keeps_its_format_field(self):
        """No evidence either way — the field is all there is, so it stands."""
        t = self._t("M-B", "Off Meta Fight Club #2", "2026-09-10")
        assert _belongs(t, "reg-mb")
        assert not _belongs(t, "reg-mc")

    def test_the_name_only_counts_inside_the_regulation_dates(self):
        """An M-B event called "Road to M-C" in August is still an M-B event."""
        t = self._t("M-B", "Road to M-C practice", "2026-08-20")
        assert _belongs(t, "reg-mb")
        assert not _belongs(t, "reg-mc")

    def test_every_event_lands_in_at_most_one_regulation(self):
        """Checked against every regulation that has a definition, not a list
        written here — a list in the test is one more place to forget."""
        events = [
            self._t("M-B", "r/VGC Regulation M-C Kickoff Cup", "2026-09-09"),
            self._t("CUSTOM", "Tenki's Cart Weekly - Reg M-C", "2026-09-10"),
            self._t("M-B", "Off Meta Fight Club #2", "2026-09-10"),
            self._t("M-B", "VGC UU Regulation M-B Weekly #6", "2026-09-12"),
        ]
        for t in events:
            assert sum(_belongs(t, k) for k in known_keys()) <= 1

    def test_a_regulation_exists_only_if_it_has_a_definition(self):
        """`reg-ma` was offered by two source adapters and defined by neither.

        Ingesting it would have listed tournaments, fetched standings and then
        failed at the database, because no reg-ma.json has ever been written.
        """
        assert "reg-ma" not in known_keys()
        assert _belongs(self._t("M-A", "An M-A event", "2026-05-01"), "reg-ma") is False
