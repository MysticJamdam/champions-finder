"""Source-of-truth builder for the Regulation M-C format definition.

The raw lists below are transcribed from published sources (recorded in
PROVENANCE). Nothing here is inferred or invented: every rule carries a
`confidence` marker, and rules where sources disagree are marked "disputed"
rather than silently resolved.

M-C is additive. No Pokemon, item or move legal in M-B was removed, so the
lists below are M-B plus what the sources record as new: 30 Pokemon, 6 Mega
Evolutions, 18 items and 12 moves.

Sources do not agree on how many Pokemon that is. Victory Road says 29
additions, pokemon.com says 24, Game8 says 22 while listing 24, MetaVGC says 36
and Pokemon Zone says 32. They are counting different things -- whether a Mega
counts as a Pokemon, whether a gender or regional form counts separately -- and
none of them is wrong on its own terms. The pool below follows MetaVGC because
it is the only source that publishes the *complete* pool rather than a delta,
cross-checked entry by entry against Pokemon Zone's itemised list of 32.

Run:  python shared/data/formats/reg-mc.py
Out:  shared/data/formats/reg-mc.json
"""

from __future__ import annotations

import json
import pathlib

OUT = pathlib.Path(__file__).with_suffix(".json")

PROVENANCE = {
    "legal_lists": {
        "url": "https://metavgc.com/regulations/regulationm-c",
        "retrieved": "2026-09-11",
        "note": "Community-maintained, and the only source publishing the complete pool "
                "rather than a delta. Its own item total (166) reconciles with the list "
                "it prints; its Pokemon total does not. Treat as best-available, not "
                "official.",
    },
    "additions_crosscheck": {
        "url": "https://www.pokemon-zone.com/champions/regulations/m-c/",
        "retrieved": "2026-09-11",
        "note": "Itemises 32 new Pokemon (Megas included), 18 new items and 15 new moves, "
                "each with typing or effect text. Every entry it lists is present below. "
                "It does NOT list Farfetch'd-Galar or Mr. Mime-Galar, which MetaVGC does; "
                "both are kept, because legality of a form follows its base species here "
                "and the Leek's own text names Sirfetch'd, whose evolution line runs "
                "through Farfetch'd-Galar.",
    },
    "dates_and_structure": {
        "url": "https://victoryroad.pro/champions-regulations/",
        "retrieved": "2026-09-11",
        "note": "States 29 Pokemon additions plus 6 new Mega Evolutions; the list itself "
                "is published as an image, so it could not be transcribed.",
    },
    "official_overview": {
        "url": "https://www.pokemon.com/us/news/get-ready-for-regulation-set-m-c-in-pokemon-champions",
        "retrieved": "2026-09-11",
        "note": "Official announcement. Names the 6 new Megas and says '24 Pokemon newly "
                "available for battle'. Publishes no legal list, and states neither an "
                "item clause nor a Mega limit.",
    },
    "stat_points": {
        "urls": [
            "https://game8.co/games/Pokemon-Champions/archives/538683",
            "https://champdex.com/guides/stat-points",
            "https://champsdex.com/posts/pokemon-champions-ev-iv-stats-guide-2026/",
        ],
        "retrieved": "2026-08-15",
        "note": "Unchanged from M-B; no source reports a change to Stat Points in M-C.",
    },
}

RULES = {
    "battle_format": {"value": "doubles", "confidence": "high"},
    "battle_team_size": {"value": 6, "confidence": "high"},
    "brought_to_battle": {"value": 4, "confidence": "high"},
    "level": {"value": 50, "confidence": "high", "note": "Auto-levelled; no XP or levelling in Champions."},
    "ivs": {"value": None, "confidence": "high", "note": "Champions has no IVs. All Pokemon are treated as perfect."},
    "stat_points": {
        "total": 66,
        "per_stat_max": 32,
        "effect_at_level_50": "+1 to the stat per SP",
        "legacy_ev_conversion": "1 SP = 8 EVs",
        "confidence": "high",
    },
    "stat_alignment": {
        "value": "Natures are called Stat Alignments and still apply the traditional +10%/-10%.",
        "confidence": "medium",
    },
    "gimmick": {"value": "mega_evolution", "confidence": "high"},
    "mega_per_battle": {
        "value": 1,
        "confidence": "disputed",
        "note": "Carried over from M-B unresolved. Several guides state one Mega Evolution "
                "per battle (team-wide, not per Pokemon); the official M-C announcement "
                "says nothing either way. NOT ENFORCED anywhere in this codebase.",
    },
    "item_clause": {
        "value": "no_duplicate_items",
        "confidence": "medium",
        "note": "Better evidenced than in M-B, where it was recorded as disputed: Victory "
                "Road and MetaVGC both state that no two Pokemon may hold the same item, "
                "and no M-C source contradicts them. What made it disputed was the "
                "pokemon.com M-B overview showing duplicate Sitrus Berry usage, which is "
                "about M-B and has no M-C equivalent. Still NOT ENFORCED anywhere in this "
                "codebase: an unenforced rule cannot corrupt data, and 'medium' is not "
                "'settled'.",
    },
    "time_limits": {
        "game": "20 minutes",
        "per_player": "7 minutes",
        "per_move": "45 seconds",
        "team_preview": "90 seconds",
        "confidence": "medium",
        "note": "Victory Road and MetaVGC agree on game/player/move; team preview is "
                "MetaVGC only.",
    },
}

# How each ingestion source spells this regulation.
#
# It lives with the regulation rather than in the source adapters, because it
# is a fact about the regulation: adding the next one should not mean editing
# every source that can fetch it. `limitless_code` is also what the title
# matcher looks for when Limitless has not yet created the code (see
# sources/limitless_vgc.py).
SOURCES = {
    "limitless-vgc": {"format_code": "M-C"},
    "vgcpastes": {"sheet_tab": "Champions M-C"},
}

STARTS = "2026-09-09"
ENDS = "2026-12-02"
# The official announcement gives the window in Pacific time -- 8 September
# 19:00 PDT to 1 December 17:59 PST -- which is the window written above in UTC,
# the timezone every other date in this repository uses.

# Where the format's name for a species is not the Pokedex entry being played.
# Unchanged from M-B: Champions' only Floette is the Eternal Flower form, and
# Mega Floette is the Mega of that form. See shared/README.md.
SPECIES_ALIASES = {
    "Floette": {
        "slug": "floette-eternal",
        "display": "Floette",
        "basis": "Champions' only Floette is the Eternal Flower form; Mega Floette "
                 "is the Mega of that form. Sources label it inconsistently.",
    },
}

# Transcribed from MetaVGC's complete pool, with two entries dropped.
#
# MetaVGC lists "Indeedee, Indeedee Female, Indeedee Male" and "Toxtricity,
# Toxtricity Amped, Toxtricity Low Key". In the Pokedex, `indeedee` and
# `indeedee-male` are the same row (sprite 876), as are `toxtricity` and
# `toxtricity-amped` (sprite 849) -- the bare entry IS the male / Amped form.
# Keeping both would put one Pokemon in the pool twice under two labels, which
# is the fragmentation the Floette alias exists to prevent. The bare name is
# kept and the redundant twin dropped, which is also how M-B lists Meowstic.
#
# The Female and Low Key entries stay: those are different Pokedex rows and
# different sprites at team preview, which is the whole basis of the search.
LEGAL_POKEMON = """
Abomasnow, Absol, Aegislash, Aerodactyl, Aggron, Alakazam, Alcremie, Altaria, Ampharos, Annihilape,
Appletun, Araquanid, Arbok, Arboliva, Arcanine, Archaludon, Ariados, Armarouge, Aromatisse, Audino,
Aurorus, Avalugg, Azumarill, Banette, Barbaracle, Basculegion, Bastiodon, Baxcalibur, Beartic,
Beedrill, Bellibolt, Blastoise, Blaziken, Camerupt, Castform, Ceruledge, Chandelure, Charizard,
Chesnaught, Chimecho, Cinderace, Clawitzer, Clefable, Cofagrigus, Conkeldurr, Corviknight,
Crabominable, Decidueye, Dedenne, Delphox, Diggersby, Ditto, Dragalge, Dragapult, Dragonite, Drampa,
Eelektross, Emboar, Emolga, Empoleon, Espathra, Espeon, Excadrill, Falinks, Farfetch'd, Farfetch'd
Galar, Farigiraf, Feraligatr, Flapple, Flareon, Floette, Florges, Forretress, Froslass, Furfrou,
Gallade, Garbodor, Garchomp, Gardevoir, Garganacl, Gengar, Gholdengo, Glaceon, Glalie, Glimmora,
Gliscor, Gogoat, Golisopod, Golurk, Goodra, Gourgeist, Grapploct, Greninja, Grimmsnarl, Gyarados,
Hatterene, Hawlucha, Heliolisk, Heracross, Hippowdon, Houndoom, Houndstone, Hydrapple, Hydreigon,
Incineroar, Indeedee, Indeedee Female, Infernape, Inteleon, Jolteon, Kangaskhan, Kingambit, Kleavor,
Klefki, Kommo O, Krookodile, Leafeon, Liepard, Lopunny, Lucario, Luxray, Lycanroc, Mabosstiff,
Machamp, Malamar, Mamoswine, Manectric, Maushold, Mawile, Medicham, Mega Absol Z, Mega Barbaracle,
Mega Baxcalibur, Mega Blaziken, Mega Dragalge, Mega Eelektross, Mega Falinks, Mega Garchomp Z, Mega
Golisopod, Mega Lucario Z, Mega Malamar, Mega Mawile, Mega Metagross, Mega Pyroar, Mega Raichu X,
Mega Raichu Y, Mega Salamence, Mega Sceptile, Mega Scolipede, Mega Scrafty, Mega Staraptor, Mega
Swampert, Meganium, Meowscarada, Meowstic, Metagross, Milotic, Mimikyu, Morpeko, Mr Mime, Mr Mime
Galar, Mr Rime, Mudsdale, Musharna, Ninetales, Noivern, Oranguru, Orthworm, Overqwil, Palafin,
Pangoro, Passimian, Patrat, Pawmot, Pelipper, Perrserker, Persian, Persian Alola, Pidgeot, Pikachu,
Pincurchin, Pinsir, Politoed, Polteageist, Primarina, Pyroar, Quaquaval, Qwilfish, Raichu,
Rampardos, Reuniclus, Rhyperior, Rillaboom, Roserade, Rotom, Runerigus, Sableye, Salamence,
Salazzle, Samurott, Sandaconda, Sceptile, Scizor, Scolipede, Scovillain, Scrafty, Serperior,
Sharpedo, Simipour, Simisage, Simisear, Sinistcha, Sirfetch'd, Skarmory, Skeledirge, Slowbro,
Slowking, Slurpuff, Sneasler, Snorlax, Spiritomb, Squawkabilly, Staraptor, Starmie, Steelix,
Stunfisk, Swalot, Swampert, Sylveon, Talonflame, Tauros, Thievul, Tinkaton, Torkoal, Torterra,
Toucannon, Toxapex, Toxicroak, Toxtricity, Toxtricity Low Key, Trevenant, Tsareena, Typhlosion,
Tyranitar, Tyrantrum, Umbreon, Vanilluxe, Vaporeon, Venusaur, Victreebel, Vileplume, Vivillon,
Volcarona, Weavile, Whimsicott, Wigglytuff, Wyrdeer, Zoroark
"""

LEGAL_ITEMS = """
Abomasite, Absolite, Absolite Z, Aerodactylite, Aggronite, Air Balloon, Alakazite, Altarianite,
Ampharosite, Aspear Berry, Audinite, Babiri Berry, Banettite, Barbaracleite, Baxcalibrite,
Beedrillite, Big Root, Binding Band, Black Belt, Black Glasses, Blastoisinite, Blazikenite,
BrightPowder, Cameruptite, Chandelurite, Charcoal, Charizardite X, Charizardite Y, Charti Berry,
Cheri Berry, Chesnaughtite, Chesto Berry, Chilan Berry, Chimechite, Choice Scarf, Chople Berry,
Clefablite, Coba Berry, Colbur Berry, Crabominite, Damp Rock, Delphoxite, Dragalgeite, Dragon Fang,
Dragoninite, Drampanite, Eelektrossite, Eject Button, Electric Seed, Emboarite, Excadrite, Expert
Belt, Fairy Feather, Falinksite, Feraligite, Floettite, Focus Band, Focus Sash, Froslassite,
Galladite, Garchompite, Garchompite Z, Gardevoirite, Gengarite, Glalitite, Glimmoranite, Golisopite,
Golurkite, Grassy Seed, Greninjite, Gyaradosite, Haban Berry, Hard Stone, Hawluchanite, Heat Rock,
Heracronite, Houndoominite, Icy Rock, Iron Ball, Kangaskhanite, Kasib Berry, Kebia Berry, King's
Rock, Leek, Leftovers, Leppa Berry, Life Orb, Light Ball, Light Clay, Lopunnite, Lucarionite,
Lucarionite Z, Lum Berry, Magnet, Malamarite, Manectite, Mawileite, Medichamite, Meganiumite, Mental
Herb, Meowsticite, Metagrossite, Metal Coat, Metronome, Miracle Seed, Misty Seed, Muscle Band,
Mystic Water, Never-Melt Ice, Normal Gem, Occa Berry, Oran Berry, Passho Berry, Payapa Berry, Pecha
Berry, Persim Berry, Pidgeotite, Pinsirite, Poison Barb, Psychic Seed, Pyroarite, Quick Claw,
Raichunite X, Raichunite Y, Rawst Berry, Red Card, Rindo Berry, Rocky Helmet, Roseli Berry,
Sablenite, Salamencite, Sceptileite, Scizorite, Scolipedeite, Scope Lens, Scovillainite, Scraftyite,
Sharp Beak, Sharpedonite, Shed Shell, Shell Bell, Shuca Berry, Silk Scarf, SilverPowder, Sitrus
Berry, Skarmorite, Slowbronite, Smooth Rock, Soft Sand, Spell Tag, Staraptorite, Starminite,
Steelixite, Swampertite, Tanga Berry, Terrain Extender, TwistedSpoon, Tyranitarite, Venusaurite,
Victreebelite, Wacan Berry, White Herb, Wide Lens, Wise Glasses, Yache Berry, Zoom Lens
"""

# M-B's 502 moves plus the 15 Pokemon Zone lists as new in M-C. Three of those
# fifteen -- Double Shock, Milk Drink and Revival Blessing -- were already in
# M-B's legal list; they are new to the *new Pokemon*, not to the format. The
# other twelve are genuinely new: Court Change, Drum Beating, Glaive Rush, Jaw
# Lock, Meteor Assault, Octolock, Overdrive, Pyro Ball, Shift Gear, Slash,
# Snipe Shot, Zing Zap.
#
# No source publishes a complete M-C move list, so this is M-B's transcription
# plus a transcribed delta rather than a fresh transcription of the whole.
LEGAL_MOVES = """
Accelerock, Acid Armor, Acid Spray, Acrobatics, Acupressure, Aerial Ace, After You, Agility, Air
Cutter, Air Slash, Alluring Voice, Ally Switch, Amnesia, Ancient Power, Apple Acid, Aqua Cutter,
Aqua Jet, Aqua Ring, Aqua Step, Aqua Tail, Armor Cannon, Aromatic Mist, Assurance, Attract, Aura
Sphere, Aura Wheel, Aurora Veil, Avalanche, Axe Kick, Baby-Doll Eyes, Baneful Bunker, Barb Barrage,
Baton Pass, Beak Blast, Beat Up, Belch, Belly Drum, Bind, Bite, Bitter Blade, Bitter Malice, Blast
Burn, Blaze Kick, Blizzard, Block, Body Press, Body Slam, Bone Rush, Boomburst, Bounce, Brave Bird,
Breaking Swipe, Brick Break, Brutal Swing, Bug Bite, Bug Buzz, Bulk Up, Bulldoze, Bullet Punch,
Bullet Seed, Burn Up, Burning Jealousy, Calm Mind, Ceaseless Edge, Charge, Charge Beam, Charm,
Chilling Water, Chilly Reception, Circle Throw, Clanging Scales, Clangorous Soul, Clear Smog, Close
Combat, Coaching, Coil, Comeuppance, Confuse Ray, Copycat, Corrosive Gas, Cosmic Power, Cotton
Guard, Cotton Spore, Counter, Court Change, Covet, Crabhammer, Cross Chop, Cross Poison, Crunch,
Crush Claw, Curse, Dark Pulse, Darkest Lariat, Dazzling Gleam, Decorate, Defog, Destiny Bond,
Detect, Dig, Dire Claw, Disable, Discharge, Dive, Double Hit, Double Shock, Double Team,
Double-Edge, Draco Meteor, Dragon Cheer, Dragon Claw, Dragon Dance, Dragon Darts, Dragon Pulse,
Dragon Rush, Dragon Tail, Drain Punch, Draining Kiss, Drill Peck, Drill Run, Drum Beating, Dual
Wingbeat, Dynamic Punch, Earth Power, Earthquake, Eerie Impulse, Eerie Spell, Electric Terrain,
Electrify, Electro Ball, Electro Shot, Electroweb, Encore, Endeavor, Endure, Energy Ball,
Entrainment, Eruption, Expanding Force, Explosion, Extrasensory, Extreme Speed, Facade, Fairy Lock,
Fake Out, Fake Tears, Feather Dance, Feint, Fell Stinger, Fickle Beam, Fiery Dance, Final Gambit,
Fire Blast, Fire Fang, Fire Lash, Fire Punch, Fire Spin, First Impression, Fissure, Flail, Flame
Charge, Flamethrower, Flare Blitz, Flash Cannon, Flatter, Fling, Flip Turn, Flower Trick, Fly,
Flying Press, Focus Blast, Focus Energy, Focus Punch, Follow Me, Forest's Curse, Foul Play,
Freeze-Dry, Frenzy Plant, Frost Breath, Future Sight, Gastro Acid, Giga Drain, Giga Impact, Gigaton
Hammer, Glaive Rush, Glare, Grass Knot, Grassy Glide, Grassy Terrain, Grav Apple, Gravity, Growth,
Guard Split, Guard Swap, Guillotine, Gunk Shot, Gyro Ball, Hammer Arm, Hard Press, Haze, Head Smash,
Headlong Rush, Heal Bell, Heal Pulse, Healing Wish, Heat Crash, Heat Wave, Heavy Slam, Helping Hand,
Hex, High Horsepower, High Jump Kick, Horn Drill, Horn Leech, Howl, Hurricane, Hydro Cannon, Hydro
Pump, Hyper Beam, Hyper Voice, Hypnosis, Ice Beam, Ice Fang, Ice Hammer, Ice Punch, Ice Shard, Ice
Spinner, Icicle Crash, Icicle Spear, Icy Wind, Imprison, Infernal Parade, Inferno, Infestation,
Ingrain, Instruct, Iron Defense, Iron Head, Iron Tail, Jaw Lock, Jet Punch, King's Shield, Knock
Off, Kowtow Cleave, Lash Out, Last Resort, Last Respects, Lava Plume, Leaf Blade, Leaf Storm, Leech
Life, Leech Seed, Life Dew, Light of Ruin, Light Screen, Liquidation, Lock-On, Low Kick, Low Sweep,
Lumina Crash, Lunge, Mach Punch, Magic Powder, Magic Room, Magnet Rise, Magnetic Flux, Make It Rain,
Matcha Gotcha, Mean Look, Mega Kick, Megahorn, Memento, Metal Burst, Metal Sound, Meteor Assault,
Meteor Beam, Meteor Mash, Milk Drink, Minimize, Mirror Coat, Misty Explosion, Misty Terrain,
Moonblast, Moonlight, Morning Sun, Mortal Spin, Mountain Gale, Mud Shot, Mud-Slap, Muddy Water,
Mystical Fire, Nasty Plot, Night Daze, Night Shade, Night Slash, No Retreat, Noble Roar, Nuzzle,
Octolock, Outrage, Overdrive, Overheat, Pain Split, Parabolic Charge, Parting Shot, Payback, Perish
Song, Petal Blizzard, Petal Dance, Phantom Force, Pin Missile, Play Rough, Pluck, Poison Fang,
Poison Jab, Poison Powder, Pollen Puff, Poltergeist, Population Bomb, Pounce, Power Gem, Power
Shift, Power Split, Power Swap, Power Trick, Power Trip, Power Whip, Protect, Psych Up, Psychic,
Psychic Fangs, Psychic Noise, Psychic Terrain, Psycho Cut, Psyshield Bash, Psyshock, Pyro Ball,
Quash, Quick Attack, Quick Guard, Quiver Dance, Rage Fist, Rage Powder, Raging Bull, Raging Fury,
Rain Dance, Rapid Spin, Razor Shell, Recover, Recycle, Reflect, Reflect Type, Rest, Reversal,
Revival Blessing, Rising Voltage, Roar, Rock Blast, Rock Polish, Rock Slide, Rock Tomb, Rock
Wrecker, Role Play, Roost, Round, Sacred Sword, Safeguard, Salt Cure, Sand Tomb, Sandstorm, Scald,
Scale Shot, Scary Face, Scorching Sands, Screech, Seed Bomb, Seismic Toss, Self-Destruct, Shadow
Ball, Shadow Claw, Shadow Punch, Shadow Sneak, Shed Tail, Sheer Cold, Shell Side Arm, Shell Smash,
Shelter, Shift Gear, Simple Beam, Sing, Skill Swap, Skitter Smack, Sky Attack, Slack Off, Slash,
Sleep Powder, Sleep Talk, Sludge Bomb, Sludge Wave, Smack Down, Smart Strike, Snap Trap, Snarl,
Snipe Shot, Snore, Snowscape, Soak, Soft-Boiled, Solar Beam, Solar Blade, Sparkling Aria, Speed
Swap, Spicy Extract, Spikes, Spiky Shield, Spirit Break, Spirit Shackle, Spit Up, Spite, Spore,
Stealth Rock, Steel Beam, Steel Roller, Steel Wing, Sticky Web, Stockpile, Stomping Tantrum, Stone
Axe, Stone Edge, Stored Power, Storm Throw, Strength Sap, String Shot, Struggle, Struggle Bug, Stuff
Cheeks, Stun Spore, Substitute, Sucker Punch, Sunny Day, Super Fang, Supercell Slam, Superpower,
Surf, Swagger, Swallow, Sweet Kiss, Sweet Scent, Switcheroo, Swords Dance, Synthesis, Syrup Bomb,
Tail Slap, Tailwind, Taunt, Tearful Look, Teatime, Teeter Dance, Temper Flare, Terrain Pulse, Thief,
Thrash, Throat Chop, Thunder, Thunder Fang, Thunder Punch, Thunder Wave, Thunderbolt, Tickle, Tidy
Up, Topsy-Turvy, Torch Song, Torment, Toxic, Toxic Spikes, Toxic Thread, Trailblaze, Transform, Tri
Attack, Trick, Trick Room, Trick-or-Treat, Triple Arrows, Triple Axel, Trop Kick, Twin Beam, U-turn,
Upper Hand, Uproar, Vacuum Wave, Venoshock, Volt Switch, Volt Tackle, Water Pulse, Water Shuriken,
Water Spout, Waterfall, Wave Crash, Weather Ball, Whirlpool, Whirlwind, Wide Guard, Wild Charge,
Will-O-Wisp, Wish, Wonder Room, Wood Hammer, Worry Seed, Wrap, X-Scissor, Yawn, Zap Cannon, Zen
Headbutt, Zing Zap
"""


def parse(block: str) -> list[str]:
    return [x.strip() for x in block.replace("\n", " ").split(",") if x.strip()]


def main() -> int:
    doc = {
        "key": "reg-mc",
        "name": "Regulation M-C",
        "game": "Pokemon Champions",
        "starts_on": STARTS,
        "ends_on": ENDS,
        "rules": RULES,
        "species_aliases": SPECIES_ALIASES,
        "sources": SOURCES,
        "provenance": PROVENANCE,
        "legal_pokemon": parse(LEGAL_POKEMON),
        "legal_items": parse(LEGAL_ITEMS),
        "legal_moves": parse(LEGAL_MOVES),
    }
    doc["counts"] = {
        "pokemon": len(doc["legal_pokemon"]),
        "items": len(doc["legal_items"]),
        "moves": len(doc["legal_moves"]),
    }
    OUT.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(f"wrote {OUT}  {doc['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
