# Champions Team Finder

Reverse-search engine for **Pokémon Champions** teams, scoped to **Regulation M-B**.

During team preview you recognise two or three of the opponent's six. You type
them in. It returns every known published team containing **all** of them.

It is not a team builder, a prediction engine, a damage calculator, or a
recommender. It looks things up, fast.

```
TEAM PREVIEW  →  ENTER 2-3 POKÉMON  →  FIND KNOWN TEAMS
```

---

## Quick start

```bash
docker compose up -d
```

```bash
python -m venv .venv && .venv/Scripts/python.exe -m pip install -e backend -e scraper
```

```bash
cp .env.example .env && .venv/Scripts/python.exe -m champions_api.seeds.load_reference
```

Mirror the sprites locally (a few hundred files, ~0.4 MB — without this the
images are missing):

```bash
.venv/Scripts/python.exe scraper/tools/fetch_sprites.py
```

```bash
.venv/Scripts/python.exe -m uvicorn champions_api.main:app --reload --port 8000
```

```bash
cd frontend && npm install && npm run dev
```

Open <http://localhost:5173>. On a fresh database there are no teams yet — load
some with either command below.

Load real Regulation M-B teams — VGCPastes first (one request, ~700 teams):

```bash
cd scraper && python -m champions_ingest.cli run vgcpastes
```

Then every Limitless tournament in the format (461 events, ~23 min, paced by
the API's advertised budget):

```bash
cd scraper && python -m champions_ingest.cli run limitless-vgc
```

Cap it while iterating:

```bash
cd scraper && LIMITLESS_MAX_TOURNAMENTS=10 python -m champions_ingest.cli run limitless-vgc
```

Optionally enrich VGCPastes rows with full builds from their linked Pokepastes
(one request per team, so it is opt-in and capped):

```bash
cd scraper && VGCPASTES_WITH_BUILDS=1 VGCPASTES_MAX_BUILDS=250 python -m champions_ingest.cli run vgcpastes
```

Every source is re-runnable: teams are keyed by `(source, source_team_key)`, so
re-running updates in place rather than duplicating.

### Corpus and timings

The live database holds **27,194 teams across 11,009 distinct compositions**,
covering every Regulation M-B event from 20 Jun 2026 onward.

| run | time |
|---|---|
| VGCPastes, sheet only (711 teams) | **~9 s** |
| VGCPastes + all 711 builds, cached | **~18 s** |
| VGCPastes + all 711 builds, first ever run | ~100 s |
| Limitless, 10 tournaments | **~13 s** |
| Limitless, **all 461 events / 26,483 teams** | ~23 min |

Three things keep this fast, and all three matter:

* **Rate limits are read, not guessed.** Limitless reports its remaining budget
  in a `RateLimit` header on every response, so requests only slow down as that
  budget runs out. Hard-spacing every request to guarantee staying under the
  limit was honouring the number while ignoring what the server actually said —
  and cost 91 s instead of 13 s.
* **Writes are batched.** Row-by-row ingestion needs a lookup per team and a
  flush per parent insert — about fourteen round-trips each, which on 500 teams
  dominated everything else. Existing keys load once, replaced memberships are
  deleted in one statement, and the object graph flushes once.
* **Pastes are cached on disk.** A Pokepaste permalink never changes, so it is
  fetched once, ever. Only the first run pays for the backfill.

Clear the cache with `rm -rf scraper/data/cache/` if you need to re-fetch.

## Publishing

The site deploys as **static files — no database, no backend**. The corpus only
changes when the scraper runs, so it ships as JSON and the search runs in the
browser. First visit pulls ~1.2 MB; searches after that cost no network at all.

```bash
python scraper/tools/export_static.py && cd frontend && npm run build
```

Then push `frontend/dist` to Cloudflare Pages, Netlify, Vercel or GitHub Pages —
all free, none needs a server. Full steps in [docs/DEPLOY.md](docs/DEPLOY.md).

Postgres stays local and becomes a build-time tool: ingestion, dedup,
fingerprints and loadout-matched spreads all still happen there. Set
`VITE_USE_API=true` to run the frontend against the FastAPI backend instead,
which serves identical shapes and is what you would deploy if the app ever needs
live data rather than a snapshot.

## Sources

| key | what | detail level | access basis |
|---|---|---|---|
| `vgcpastes` | VGCPastes community repository — 711 teams | species + items; full builds with `--with-builds` | published Google Sheet, read via its own CSV export; `robots.txt` has `Allow: /spreadsheet` |
| `limitless-vgc` | Limitless VGC standings — 26,483 teams from all 461 Reg M-B events | species, item, ability, nature, moves — **no stat points** | documented public JSON API, no key required; `robots.txt` is `Disallow:` (nothing barred); advertised 50 req/5 min tracked from response headers |
| `local-pastes` | your own exported pastes in `scraper/data/inbox/` | whatever the paste contains | local files |
| `dev-sample` | synthetic data for UI work | full | generated; disabled unless `CHAMPIONS_ALLOW_SAMPLE=1` |

Teams belong to the players who built them. Every row keeps its source URL and
author, and the UI links back to the original.

---

## What is known about Regulation M-B

Sourced, not assumed. The full rule set with per-rule confidence markers and
source URLs lives in `shared/data/formats/reg-mb.json`.

| | |
|---|---|
| Active | 17 Jun – 9 Sep 2026 |
| Format | Double Battles, Battle Team of 6, bring 4 |
| Level | 50, auto-levelled |
| **IVs** | **None. Champions has no IVs.** |
| **EVs** | **Replaced by Stat Points**: 66 total, max 32 per stat (1 SP ≈ 8 legacy EVs) |
| Natures | Exist, renamed **Stat Alignment** |
| **Gimmick** | **Mega Evolution.** There is no Tera in Champions. |
| Legal pool | 224 Pokémon / 148 items / 502 moves |

Two rules are **disputed between sources** and are therefore recorded but
**never enforced** anywhere in the code: the one-Mega-per-battle limit, and
whether an item clause applies. See `rules.*.confidence` in the format JSON.

This shapes the schema directly: there is no `ivs` column and no `tera_type`
column, and `evs` is `stat_points`. If a source supplies Tera or IV data anyway
it is preserved in the build's `extra` JSONB and shown as unmodelled, rather
than being dropped or mapped onto something it isn't.

---

## Popularity, and why most teams don't have one

Neither real source publishes usage counts. Rather than invent a number,
`popularity` stays NULL and ranking falls to **`species_count`** — how many
published teams use that exact six. That is a real, checkable figure computed
from the corpus, and at full scale it is decisive: the dominant Reg M-B
composition appears **964 times**, and searching any three of its members puts
it top with an 877× count against the next answer's 92×.

The UI shows `N uses` only when a source actually supplied a usage figure, and
`N× listed` otherwise. The two are never conflated.

## Why the legal list is read at base-species granularity

The published legal list names base species — `Ninetales`, `Rotom`, `Charizard`
— while real teams run `Ninetales-Alola`, `Rotom-Wash` and `Charizard-Mega-Y`
(and the same list separately marks Charizardite Y as a legal item). Taking it
literally rejected a third of every real source.

So **a form is accepted whenever its base species is legal.** This costs nothing
in search correctness, because the index is keyed on base species anyway, and
the exact form is preserved for the team sheet. Species with no legal base are
still rejected — `Watchog` is not in the M-B list and does not get in.

## Stat spreads, and where they come from

VGCPastes publishes full builds through each team's linked Pokepaste, including
stat points and an in-game **rental code** — both are ingested, and the rental
code is shown (and copyable) on the team sheet when the sheet still marks it
live.

The Limitless API publishes no spreads at all, which is 26,510 teams. Rather
than leave those blank or make something up, a team can borrow a spread from an
identically-built published list — matched on all six species, items, abilities,
alignments and movesets via `teams.loadout_fingerprint`.

That borrowed spread is **never written to the database**. It is returned as a
reference, attributed to the list it came from, labelled in the UI both in a
banner and on each card, and drawn in a muted colour. Where two matching lists
disagree on the spread, nothing is shown at all.

Justification, measured on the live corpus: **638 of 641** loadouts that carry
spreads carry exactly one. Same six, same items, same abilities, same natures,
same 24 moves — the spread follows.

## Mega forms are different Pokémon

A team built around Mega Tyranitar is not the team built around Choice Scarf
Tyranitar — in the corpus Tyranitar holds Tyranitarite 1,678 times and Choice
Scarf 323 times. So the two are stored, displayed and counted separately.

Sources publish the pre-Mega species plus the stone (`Tyranitar @ Tyranitarite`),
so the form is derived at ingest from a stone → form mapping built by longest
common prefix, which absorbs the irregular names (`Blastoisinite`→blastoise,
`Sablenite`→sableye, `Manectite`→manectric). Review the derived mapping with:

```bash
python -m champions_api.seeds.load_reference --show-megas
```

Megas are **excluded from autocomplete**, because Mega Evolution happens during
the battle — you never see one at team preview, so offering it as something to
type would offer a search you cannot make.

## Why searching a base species finds its Mega

Mega Evolution happens *during* the battle. At team preview you see
**Metagross**, never **Mega Metagross**.

So the search index (`teams.pokemon_ids`) stores **base species ids**, and
searching `Metagross` matches a team running Mega Metagross. The exact form is
kept separately in `team_pokemon` for the team sheet. Searching `Mega Metagross`
resolves to the same base and returns the same teams.

---

## Layout

```
backend/    FastAPI + SQLAlchemy. Reads the DB, never writes teams.
frontend/   React + TypeScript + Vite + Tailwind. Reads the API only.
scraper/    Ingestion. Writes the DB, never talks to the API.
shared/     Reference data: pokedex.json, formats/reg-mb.json, learnsets.
docs/       DESIGN.md — architecture, schema, search strategy, known problems.
```

`scraper` depends on `backend` for the SQLAlchemy models, so the ingestion
pipeline and the API cannot drift apart.

## API

| endpoint | |
|---|---|
| `GET /api/pokemon` | full legal index (224 entries, 56 KB, fetched once) |
| `GET /api/pokemon/search?q=` | server-side name search |
| `GET /api/pokemon/{id}` | one species |
| `GET /api/teams/search?pokemon=a,b,c` | **teams containing ALL of them** |
| `GET /api/teams/{id}` | full team sheet |
| `GET /api/formats` · `GET /api/sources` | metadata |

The frontend fetches `/api/pokemon` **once** and filters locally, so
autocomplete costs zero network round-trips per keystroke. Search fires
automatically on selection — there is no Search button — and the previous
results stay on screen while the next load, so the list never blanks.

Search state lives in the URL (`/?p=incineroar,gholdengo`): back/forward work,
results are shareable, and reloads restore instantly.

## Adding a data source

Add one file to `scraper/champions_ingest/sources/`. The registry discovers it
automatically. Subclass `Source`, yield `NormalizedTeam` objects, done.

For anything that fetches over HTTP, subclass `HttpSource` and fetch through
`self.client` — it enforces robots.txt (failing **closed** on an unreadable
robots.txt), per-host rate limiting, crawl-delay, and an identifying
User-Agent. You must also explicitly set `automated_access_allowed = True` with
a `license_note` justifying it; the base class refuses to construct otherwise.
That check is mechanical — it cannot evaluate a site's terms of service or the
copyright status of what you collect. That judgement stays with you.

## Tests

```bash
.venv/Scripts/python.exe -m pytest
```

Unit tests cover name resolution, fingerprinting, stat point limits, and the
paste parser — including the `EVs:`-that-are-really-stat-points discriminator.

Integration tests assert the property the product cannot get wrong: **no result
may ever be missing a searched Pokémon**, results shrink monotonically as the
query grows, and no composition is listed twice.

`test_ingested_data.py` checks the real corpus for data that parses cleanly and
is quietly wrong — the denormalized search array staying in sync with actual
membership, spreads inside the format's limits, absence stored as SQL NULL, and
**every build's moves being learnable by the Pokémon they are attached to**.
That last one exists because a source listing its six in a different order from
its own summary columns produced perfectly valid-looking teams with every build
on the wrong slot; nothing else caught it.

All integration tests skip cleanly if no teams are ingested.

---

## ⚠️ Sample data

`dev-sample` generates **synthetic teams**. Every species, item, move and
ability in it is legal and learnable, and every spread obeys the 66/32 stat
point limits — but the team compositions, popularity numbers, and player names
are invented. It is disabled unless `CHAMPIONS_ALLOW_SAMPLE=1`, flagged
`is_sample` in the database, badged in the UI, and deletable in one command.

Do not read strategic meaning into it, and do not ship it.
