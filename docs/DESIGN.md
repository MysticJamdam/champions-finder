# Champions Team Finder — Design

Reverse-search engine for Pokémon Champions teams, scoped to **Regulation M-C**
(9 Sep – 2 Dec 2026). M-B is kept as a loadable format, not deleted.

> During team preview you recognise 2–3 of the opponent's six. You type them in.
> The app returns every *known, published* team containing **all** of them.
>
> It does not predict, build, recommend, or calculate. It looks things up.

---

## 0. Regulation M-C: what is actually known

Everything below is sourced, not assumed. Rules are stored in
`shared/data/formats/reg-mc.json` with a `confidence` marker per rule, and the
disputed ones are **not enforced anywhere in the codebase**.

| Fact | Value | Confidence |
|---|---|---|
| Active window | 9 Sep 2026 – 2 Dec 2026 | high |
| Battle format | Double Battles | high |
| Battle Team size | 6, bring 4 | high |
| Level | 50, auto-levelled | high |
| **IVs** | **Do not exist in Champions** | high |
| **EVs** | **Replaced by Stat Points (SP)**: 66 total, max 32 per stat, +1 stat per SP at L50 (1 SP ≈ 8 legacy EVs) | high |
| Natures | Exist, renamed **Stat Alignment**, still ±10% | medium |
| **Gimmick** | **Mega Evolution** (there is no Tera in Champions) | high |
| Megas per battle | 1 (team-wide) | **disputed** — not enforced |
| Item clause | No two Pokémon hold the same item | medium — **still not enforced** |
| Legal pool | 258 Pokémon / 166 items / 514 moves | medium (community list) |

M-C is purely additive over M-B: 30 Pokémon, 6 Mega Evolutions, 18 items and 12
moves arrive, and nothing is removed. Two details of that deserve naming.

**Three species now have two Mega Stones.** Absolite Z, Garchompite Z and
Lucarionite Z sit beside the plain stones Absol, Garchomp and Lucario already
had. The stone→Mega mapping reads the trailing letter to tell them apart, which
previously understood only X and Y; without Z both stones point at the same Mega
and the three new ones are unreachable.

**The item clause moved, the code did not.** M-B recorded it as `disputed`
because Victory Road asserted it while the official pokemon.com overview showed
duplicate Sitrus Berries. For M-C, Victory Road and MetaVGC agree and nothing
contradicts them, so it is recorded at `medium` — and still enforced nowhere. A
rule that is not enforced cannot corrupt data if the sources turn out to be
wrong, and `medium` is not `settled`.

Three schema consequences fall straight out of this, and they are the reason the
schema below deviates from the one in the brief:

1. **No `ivs` column exists.** Champions has no IVs to store.
2. **No `tera_type` column exists.** The gimmick is Mega Evolution, which is
   already fully expressed by the held Mega Stone plus the Mega form species —
   it needs no extra column.
3. **`evs` becomes `stat_points`**, validated as 0–32 per stat, ≤66 total.

### The insight that drives the whole search design

**Mega Evolution happens *during* the battle, not at team preview.** At preview
you see *Metagross*, never *Mega Metagross*. So the search index is keyed on
**base species**, and a search for `Metagross` must match a team running
Mega Metagross.

But that is a statement about *matching*, not about *identity*. Mega Tyranitar
and Tyranitar are different Pokémon and the teams built around them are
different teams — in the live corpus Tyranitar holds Tyranitarite 1,678 times
and Choice Scarf 323 times. The two axes are therefore separated:

| | keyed on | why |
|---|---|---|
| `teams.pokemon_ids` (matching) | **base species** | you cannot tell them apart at preview |
| `species_fingerprint` (identity) | **exact form** | they are not the same team |

Searching `Tyranitar` returns both, as two clearly distinct result rows.

Sources publish the pre-Mega species plus the stone (`Tyranitar @ Tyranitarite`),
so the form is derived at ingest from `items.mega_pokemon_id` — built by matching
each stone to the species it shares the longest prefix with, which absorbs the
irregular spellings (`Blastoisinite`→blastoise, `Sablenite`→sableye,
`Manectite`→manectric, `Feraligite`→feraligatr). The full derived mapping prints
for review under `load_reference --show-megas`; a wrong link there would
mislabel a Pokémon on every team holding that stone.

Mega forms **are** in autocomplete and are separately searchable. An earlier
version excluded them, reasoning that a Mega is never visible at preview so
offering one would be offering a search you cannot make. That was too narrow:
narrowing *after* preview is a real use, and matching is form-exact anyway —
"Mega Tyranitar" returns the 1,680 lists built around it, "Tyranitar" returns
all 2,261.

### Form aliases

A format's name for a species is not always the Pokédex entry being played.
**Every Floette in Champions is the Eternal Flower form**, and Mega Floette is
the Mega of that form — so the format has exactly one Floette, and it is not the
Pokédex's base entry.

`species_aliases` records that: the format's own label ("Floette") is kept for
display while the entry behind it is `floette-eternal`, which gives the right
sprite. Base-species search is unaffected — `floette-eternal` still has base
`floette`.

An alias **replaces** the base entry in the pool rather than sitting beside it.
That is the opposite of what a Mega needs, where Mega Tyranitar is added
*alongside* Tyranitar. The two mechanisms must not be confused: an alias says
*this format only ever plays that form*, a Mega is a second distinct Pokémon.

The sources disagree on spelling: Limitless writes the same Pokémon as
`floette-eternal` 2,108 times and plain `floette` 214 times, and Light of Ruin
appears under both labels. Both resolve to the single entry, which is what stops
one Pokémon fragmenting across two rows.

That split was once read as evidence of two distinct Pokémon, and the alias was
removed on that basis. It was wrong: source labelling inconsistency is
indistinguishable from a real distinction using the corpus alone. Where a
format-level fact settles it, record the fact — the counts are evidence about
the sources, not about the game.

---

## 1. Architecture

```
                    shared/data/          ← pokedex.json, formats/reg-mc.json
                         │                  (provenance-tracked reference data)
        ┌────────────────┼────────────────┐
        ▼                ▼                ▼
   scraper/          backend/         frontend/
   ingestion   ──▶   FastAPI    ◀──   React+Vite
   (writes DB)       (reads DB)       (reads API)
        └──────▶  PostgreSQL  ◀──────────┘
```

The scraper never talks to the API and the frontend never talks to the DB.
The scraper depends on `backend` only for the SQLAlchemy models (installed
editable, `pip install -e ../backend`) so the two can never drift apart.

---

## 2. Database schema

Normalized core, with **one denormalized array** carrying the search.

```
sources ───┐
formats ───┼──▶ teams ──▶ team_pokemon ──▶ builds ──▶ build_moves ──▶ moves
pokemon ───┘                    │             └──▶ items
   └── pokemon_aliases          └── pokemon (exact form + base species)
```

`teams` carries the search-critical columns:

| column | why |
|---|---|
| `pokemon_ids int[]` | **sorted, deduped BASE species ids** — the search index |
| `form_pokemon_ids int[]` | exact forms, for display/filtering |
| `species_fingerprint` | sha256 of the sorted six base species → "same six" |
| `build_fingerprint` | sha256 including items/abilities/moves → "same build" |
| `(source_id, source_team_key)` | unique; makes re-ingest idempotent |

`builds` deliberately has **no `ivs` and no `tera_type`**. It has
`stat_points jsonb`, `stat_alignment`, `ability`, `item_id`, and an `extra jsonb`
escape hatch for anything a source supplies that we can't yet model.

---

## 3. Search strategy

The query is relational division — "teams containing *all* of these" — and the
naive form (`GROUP BY team_id HAVING COUNT(DISTINCT …) = N`) has to aggregate
over every candidate row.

Instead: a **GIN index on `teams.pokemon_ids`** and PostgreSQL's array
containment operator.

```sql
SELECT * FROM teams
WHERE format_id = :fmt
  AND pokemon_ids @> ARRAY[:incineroar, :farigiraf, :rillaboom]
ORDER BY popularity DESC NULLS LAST, published_on DESC NULLS LAST
LIMIT 50;
```

One index scan, no join, no aggregation, no `HAVING`. Stays flat as the team
count grows. No Elasticsearch — there is no demonstrated need, and `@>` on a GIN
index is the *better* tool for set containment anyway.

**Ranking.** With strict `@>` every result is by definition an N/N match, so the
brief's rank key #1 (match count) is constant and the real ordering is
popularity → recency. When strict returns zero, the API falls back to a clearly
labelled `partial` set (`&&` overlap, ranked by intersection size) — useful when
you misread a sprite. The two sets are never mixed in the response.

---

## 4. API

| endpoint | purpose |
|---|---|
| `GET /api/pokemon` | **full legal index for the format** — the whole point |
| `GET /api/pokemon/search?q=` | server-side name/alias search |
| `GET /api/pokemon/{id}` | single species |
| `GET /api/teams/search?pokemon=a,b,c` | the core query |
| `GET /api/teams/{id}` | full team sheet |
| `GET /api/formats`, `GET /api/sources` | metadata |

`GET /api/pokemon` returns all 224 legal Pokémon in 56 KB. The frontend fetches
it **once** and filters locally, so autocomplete costs **zero network round-trips
per keystroke**. That is the single biggest contributor to the app feeling
instant, and it is only possible because the legal pool is small.

Measured on the live corpus — **27,194 teams / 11,009 compositions** (keep-alive,
median of 10):

| request | median | p90 | result set |
|---|---|---|---|
| `/api/teams/search` (1 Pokémon — worst case) | 94 ms | 190 ms | 3,151 comps from 8,386 records |
| `/api/teams/search` (2 Pokémon) | 69 ms | 89 ms | 818 comps from 4,287 |
| `/api/teams/search` (3 Pokémon — the real use case) | 52 ms | 95 ms | 183 comps from 1,606 |
| `/api/teams/{id}` | 7 ms | 7 ms | — |
| `/api/pokemon` (once per session) | 9 ms | — | 224 entries, 56 KB |

Going from 400 to 27,194 teams moved the three-Pokémon case from 21 ms to
52 ms — the GIN containment scan barely notices, and what growth there is comes
from counting and collapsing the larger match set, not from finding it.

---

## 5. Frontend

```
App
├── SearchPage
│   ├── PokemonCombobox      local fuzzy filter, full keyboard nav
│   ├── SelectedChips        [ Incineroar × ] …
│   └── ResultsList → TeamRow   six sprites, matches highlighted
└── TeamPage → TeamSheet → BuildCard ×6
```

State lives in the **URL** (`/?p=incineroar,farigiraf,rillaboom`), so back/forward
work, results are shareable, and a reload restores instantly. TanStack Query
caches the search; the species index is cached indefinitely.

### One place knows which regulation is current

`shared/data/formats/index.json` names it, `champions_api/formats.py` reads it,
and everything else asks: the API's `active_format`, the ingestion CLI, the
tools, the export's default section. Each regulation's own definition also
carries how every source spells it, so adding one is a new file plus a
one-line change to `index.json`.

That was not free to arrive at. The regulation key had been written into the
API settings, both source adapters, three tools and the tests, and those copies
disagreed — two adapters offered `reg-ma`, which has no definition file and
could never have been ingested past the first database write. Scattered
identity is also what let a test search an M-B team's six inside M-C and report
the product's core guarantee as broken.

### Regulations are separate sections, not a filter

M-B and M-C are different legal pools with different metas, and every team
belongs to exactly one of them. Nothing in the product ever wants both at once:
a search is run against the regulation you are about to play.

So the export writes one directory per regulation with its own `reference.json`,
`teams.json` and shards, indexed by `data/formats.json`, and the app loads a
regulation only when you open it. Opening the app pays for the current
regulation alone — which matters, because the finished M-B corpus is an order of
magnitude bigger than a regulation three weeks old, and making every user
download it to search M-C would be paying the cost of history on every visit.

The alternative — one corpus with a format column — would have meant shipping
both to everyone and filtering in the browser, and a legal pool that is the
union of two regulations, which is the one thing autocomplete must not be: it
would offer Rillaboom while you are searching M-B.

The regulation lives in the URL too (`?f=reg-mb`), for the same reason the
selection does: the same six Pokémon mean different things in each, so a link
that dropped it would point at the wrong answer rather than a stale one. A bare
URL means the deploy's default, which is the current regulation.

Switching regulation keeps the selection rather than clearing it. Picks are
spelled as slugs, which mean the same thing everywhere, so the ones that are
legal in both carry over — and the ones that are not are **named in a notice
and left in the URL**, so switching back restores the search exactly. Dropping
them silently would leave a search that quietly means something narrower than
what is on screen.

---

## 5a. Ranking without a popularity signal

Neither real source publishes usage counts, so `teams.popularity` is almost
always NULL. Fabricating one would make the column a lie, so ranking instead
leans on `teams.species_count` — how many published source records use that
exact six, denormalized from `species_fingerprint` after each ingest run.

```
ORDER BY popularity DESC NULLS LAST,   -- honoured when a source supplies it
         species_count DESC,           -- the real signal in practice
         published_on DESC NULLS LAST
```

It is recomputed per run rather than maintained per row, because adding one team
changes the count for every team sharing its six. On the live corpus the top
composition appears 49 times, which is exactly the "is this a known team?"
signal the product exists to surface.

## 6. Ingestion

```
scraper/champions_ingest/
  core/      models.py (NormalizedTeam), pipeline.py, registry.py, polite.py
  sources/   base.py, showdown_paste_dir.py, …          ← add one file per source
  parsers/   showdown_paste.py
  normalizers/ species.py, text.py                       ← "in cineroar" → Incineroar
  dedup/     fingerprint.py
  db/        writer.py                                   ← idempotent upsert
```

Every source subclasses `Source` and yields the same `NormalizedTeam`. Species
normalization is a five-stage ladder: exact slug → alias table → form
abbreviation → punctuation/whitespace-stripped match → bounded fuzzy match, with
anything below threshold **rejected and reported** rather than guessed.

The form-abbreviation rung exists because fuzzy matching is good at absorbing
typos and bad at knowing what a suffix means. Limitless writes `indeedee-f`,
which is a 0.94 fuzzy match for `indeedee` — the **male** form, a different
sprite at team preview. Indeedee-F is one of the most-played Pokémon in M-C, so
that is not a rounding error; `basculegion-f` and `meowstic-f` have the same
shape. Gendered suffixes are therefore expanded explicitly, and the ladder is
run to exhaustion on *both* vocabularies — the legal pool and the whole Pokédex
— before either is allowed to fuzzy-match. An exact answer from the second
vocabulary beats a guess from the first.

`polite.py` enforces robots.txt (failing **closed** on an unreadable one) and
per-host rate limiting for any HTTP source. `HttpSource` refuses to construct
unless the subclass explicitly declares `automated_access_allowed` with a
`license_note`.

### Live sources

| source | access basis | detail |
|---|---|---|
| `vgcpastes` | Published Google Sheet, read via its own CSV export. `docs.google.com/robots.txt` has `Allow: /spreadsheet` ahead of the trailing `Disallow: /`. One request for ~712 teams. | species + items; full builds via linked Pokepastes when `--with-builds` |
| `limitless-vgc` | Documented public JSON API, no key required. `limitlessvgc.com/robots.txt` is `Disallow:` (nothing barred). Advertises `50-in-5min`; the source spaces requests 6.5s apart to match. | species, item, ability, nature, moves. **No stat points.** |

Neither is scraped as rendered HTML — both expose structured data, which is
politer and far less brittle.

### Which regulation a tournament belongs to

Limitless tags each tournament with a `format` code, and for a whole regulation
that field is the answer. At a changeover it is not.

A week into Regulation M-C, Limitless has not created an M-C code. All 44 M-C
events on the site are filed under something else — `CUSTOM` or `M-B`,
including the 165-player *r/VGC Regulation M-C Kickoff Cup*. Reading the field
alone therefore does two wrong things at once. It finds **zero** M-C events
(every one of the 2,762 tournament teams in this corpus was matched by name),
and it quietly files several hundred M-C teams into the M-B corpus, where the
ones built entirely from M-B-legal species are undetectable.

So the tournament **name** is read too, and believed over the field when the two
disagree: an organiser who types "Reg M-C" in the title of an event held during
M-C is stating the regulation, while the field may only mean they never changed
a dropdown. Two guards keep that from over-reaching:

* The letter is matched as a **token**, not a substring — "Champions-MC" and
  "BPL MC KICKOFF" count, the "mc" inside "Smackdown" does not.
* The name only counts **inside that regulation's own dates**, read from its
  format definition. An M-B event called "Road to M-C" held in August stays in
  M-B.

What this deliberately does not do is reassign an event on its date alone. An
event held during M-C, filed as M-B, whose name says nothing, stays in M-B:
there is no evidence either way, and reading the calendar as evidence would move
genuine M-B side events. Those are the only teams still misfiled, and only until
Limitless adds the code — at which point the `FORMAT_CODES` entry that already
names `M-C` starts matching and the name rule simply stops being the only thing
finding them.

### Keeping ingestion fast without being rude

A first pass took 91 s for 14 tournaments and 6.5 minutes to enrich 260 teams.
Profiling put almost none of that in the network:

| | before | after |
|---|---|---|
| Limitless, 14 tournaments | 91 s | **13 s** (6 s of it HTTP) |
| VGCPastes, 711 teams + builds | ~18 min | **18 s** cached / 100 s cold |

Three causes, in order of size:

1. **Writes, not fetches.** Row-by-row ingestion did a SELECT per team plus a
   flush after every parent insert to obtain the id its children needed —
   ~14 round-trips per team, ~145 s of the 151 s run. Batched: existing keys
   load in one query, replaced memberships delete in one statement, and the
   object graph is built through relationships and flushed once.
2. **A guessed rate limit.** Limitless advertises `50-in-5min` *and reports the
   remaining budget in every response*. Hard-spacing requests 6.5 s apart
   honoured the number while ignoring the server. `PoliteClient` now tracks the
   advertised budget per host and only backs off as it runs out.
3. **Re-fetching immutable documents.** A Pokepaste permalink cannot change, so
   `DocumentCache` stores it once and re-runs never request it again. Mutable
   URLs — listings, standings, the sheet — are always fetched fresh.

Concurrency helps least and is capped at a browser-like handful of connections;
per-host spacing is still enforced across threads.

### Two data traps these sources exposed

**1. `EVs:` that are not EVs.** Pokepaste has no concept of stat points, so
Champions teams exported through it come out labelled `EVs:` while carrying SP
values (`EVs: 20 HP / 32 Def / 10 SpA / 4 Spe` — sums to 66). Dividing by 8
would silently destroy every spread. `looks_like_stat_points()` discriminates on
the format's own limits: nothing above 32 in a stat or 66 in total can be a
meaningfully invested legacy spread.

**2. A legal list written at base-species granularity.** The published list says
`Ninetales`, `Rotom`, `Charizard`; real teams run `Ninetales-Alola`,
`Rotom-Wash`, `Charizard-Mega-Y` — and the same list marks Charizardite Y legal.
Read literally it rejected 264 of 712 real teams. A form is therefore accepted
whenever its **base species** is legal, which costs nothing in search
correctness because the index is keyed on base species anyway. Species with no
legal base are still rejected.

**3. A summary that does not share its source's ordering.** VGCPastes' sheet has
both per-slot species columns and a link to the team's Pokepaste — and the two
list the six in *different orders*. Merging build fields onto the sheet's rows
by position gave Charizard a Whimsicott moveset on 259 teams. Every field was
individually valid, every row wrote cleanly, and nothing downstream noticed.
The paste is now used as the whole record rather than merged field-by-field,
and `test_ingested_data.py` cross-checks every ingested move against the
species' real learnset so a recurrence of this class of bug fails the suite.

---

## 7. MVP scope

Postgres → reference data → ingestion CLI → search API → React UI with
autocomplete, multi-select, results, and team detail. Dev sample data is
generated into `source_key='dev-sample'` and is deletable with one command.

---

## 7a. Results are one row per composition

On real data a strong composition recurs heavily — the current top Reg M-B six
appears 49 times across a fortnight of tournaments, played by 49 different
people. Listing each source record separately buried every other answer under
one archetype and made the result list unscannable, which is fatal for something
used with a battle timer running.

So `search_exact` collapses on `species_fingerprint` via `DISTINCT ON`, returning
one representative per composition with `species_count` as its recurrence, and
reports both figures: *31 matching teams from 100 published lists*. This is also
closer to the original brief, where "Team A … 842 uses" was one composition with
a count rather than 842 rows.

## 8. Known problems

1. **The legal list is community-sourced.** Its Mega counts don't fully
   reconcile with Victory Road's framing. Recorded with provenance, easy to swap.
2. **Popularity is not comparable across sources.** A tournament count and a
   community-site count mean different things; the UI labels the source rather
   than merging them into one number.
3. **Same six ≠ same team.** Two teams can share all six species and play
   completely differently, hence the separate build fingerprint.
4. **Build coverage is uneven, and spreads are bridged rather than invented.**
   The Limitless API publishes no stat points at all (26,510 teams); VGCPastes
   publishes them via each team's linked Pokepaste (~660 teams).

   Where a spread-less team's **loadout** matches a published list exactly — all
   six species, items, abilities, alignments and movesets — the spread is
   borrowed and shown *attributed to that list*, never written onto the team.
   On the live corpus 638 of 641 such loadouts carry exactly one spread, so the
   inference is well-founded; the 3 that disagree are skipped rather than
   guessed at, and a test asserts no borrowed spread ever reaches the database.

   `teams.loadout_fingerprint` is the key that makes this possible: the build
   fingerprint minus the spread.
5. **Mega forms are derived from the held stone, not published directly.** Both
   real sources list the pre-Mega species plus the stone, so the form comes from
   `items.mega_pokemon_id`. A team whose source omitted the item keeps its base
   species and will fingerprint separately from the same team with the item
   recorded — rare in practice, since both sources supply items.
6. **Floette-Eternal and similar forms are collapsed to their base**, because
   the Pokedex build filters them as cosmetic. Harmless for search, slightly
   lossy on the team sheet.
6. **Sprites are mirrored locally**, not hotlinked. Hotlinking the upstream repo
   cost an extra DNS + TLS handshake and ~52 ms per sprite (333 ms tail) across
   the ~150 a results page renders — seconds of waiting for images that never
   change. `scraper/tools/fetch_sprites.py` mirrors the format's pool (304 files,
   0.4 MB) into `frontend/public/sprites/`, making them same-origin and cached:
   the same fetch now takes ~26 ms.

   The mirror is gitignored — these are third-party assets, and copying them
   locally for performance is a different question from redistributing them from
   a public deployment. Point `SPRITE_BASE_URL` at a CDN you control for that.
