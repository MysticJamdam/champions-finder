# Champions Team Finder

**Reverse-search engine for Pokémon Champions teams.**

### 🔎 [main.champions-finder.pages.dev](https://main.champions-finder.pages.dev)

You are in team preview. You recognise two or three of the opponent's six. Type
them in and find every published team that contains **all** of them — ranked by
how often that exact six actually shows up.

It does not predict, build, recommend or calculate damage. It looks things up,
fast, while your battle timer is running.

```
TEAM PREVIEW  →  TYPE 2-3 POKÉMON  →  KNOWN TEAMS
```

---

## What you get

Search `Rillaboom · Sneasler · Kingambit` and you get the 332 published lists
containing all three, collapsed to one row per composition — matched Pokémon in
colour, everything else greyed:

```
60×   Mega Salamence · Kingambit · Arcanine-Hisui · Rillaboom · Basculegion · Sneasler   3/3
34×   Mega Floette · Incineroar · Rillaboom · Sneasler · Kingambit · Mega Salamence      3/3
25×   Mega Salamence · Mega Floette · Rillaboom · Sneasler · Kingambit · Basculegion     3/3
```

Open any result for the full team sheet: items, abilities, Stat Alignments, Stat
Points, moves, the in-game **rental code** where one exists, and a link to the
player's original list.

**Two regulations, switchable in the header.** M-C is what you get by default,
because it is what you are playing; M-B is still there because a finished
regulation is the better corpus to study.

| | Regulation M-C | Regulation M-B |
|---|---|---|
| Teams | **3,187** | **38,181** |
| Distinct compositions | 1,897 | 15,014 |
| Events | 45 | 646 |
| Active | 9 Sep – 2 Dec 2026 | 17 Jun – 9 Sep 2026 |
| | *default* | |

M-C is a week old, so its corpus is young and grows daily — re-run the scraper
and the export (below) and the counts move with it.

They are separate corpora, not one list with a filter: different legal pools,
different metas, and each is fetched only when you open it. So the first visit
pays for M-C alone (0.8 MB), not for M-B's 9.7 MB of finished history. The
regulation travels in the URL (`?f=reg-mb`), so a shared search still means what
it meant.

| | |
|---|---|
| Search speed | ~1 ms, no network |

---

## How it works

**No database in production.** The corpus only changes when the scraper runs, so
it ships as ~1.2 MB of gzipped JSON and the search runs in your browser. No
server, no cold start, works offline. Postgres stays a build-time tool.

**Matching is form-exact, with one exception.** Ninetales and Ninetales-Alola are
different sprites at team preview, so they are different searches — and so are
Indeedee and Indeedee-F, which is why an abbreviated `indeedee-f` from a source
is expanded rather than left to fuzzy-match onto the male form. Mega Evolution
is the exception — it happens *during* the battle, so searching `Tyranitar`
returns both the Mega and Choice Scarf builds, as separate results.

**Popularity is measured, not invented.** Neither source publishes usage counts,
so ranking uses how many published lists share that exact six — a figure computed
from the corpus rather than made up.

The reasoning behind these, and the traps found along the way, is in
[docs/DESIGN.md](docs/DESIGN.md).

---

## Run it locally

```bash
docker compose up -d
```

Any PostgreSQL works — point `DATABASE_URL` at an existing server instead if you
have one, and skip the container.

```bash
python -m venv .venv && .venv/Scripts/python.exe -m pip install -e backend -e scraper
```

```bash
cp .env.example .env && .venv/Scripts/python.exe -m champions_api.seeds.load_reference
```

For the second section, load M-B's pool too — one regulation per run:

```bash
.venv/Scripts/python.exe -m champions_api.seeds.load_reference --format reg-mb
```

```bash
.venv/Scripts/python.exe scraper/tools/fetch_sprites.py
```

Load real teams — VGCPastes is one request plus one per linked Pokepaste,
Limitless takes ~25 minutes the first time for a finished regulation and minutes
after that (standings are cached on disk):

```bash
cd scraper && VGCPASTES_WITH_BUILDS=1 python -m champions_ingest.cli run vgcpastes && python -m champions_ingest.cli run limitless-vgc
```

Repeat with `--format reg-mb` for the other section; skip it if you only want
the current regulation, and the switcher simply will not appear.

Then export and run the frontend:

```bash
.venv/Scripts/python.exe scraper/tools/export_static.py
```

```bash
cd frontend && npm install && npm run dev
```

Open <http://localhost:5173>. Set `VITE_USE_API=true` to run against the FastAPI
backend instead of the static export.

## Update the live site

```bash
cd scraper && VGCPASTES_WITH_BUILDS=1 python -m champions_ingest.cli run vgcpastes && python -m champions_ingest.cli run limitless-vgc
```

Ingestion runs one regulation at a time — `--format reg-mb` for the other one —
defaulting to `ACTIVE_FORMAT` (`reg-mc`). `VGCPASTES_WITH_BUILDS=1` follows each
linked Pokepaste; without it no team gets a stat spread, and the borrowed-spread
feature has nothing to borrow from.

```bash
python scraper/tools/export_static.py && cd frontend && npm run build
```

The export writes **every** regulation that has teams, each into its own
directory, and points the app at `ACTIVE_FORMAT`.

```bash
wrangler pages deploy dist --project-name champions-finder
```

Deploys to Cloudflare Pages, Netlify, Vercel or GitHub Pages — all free, none
needs a server. See [docs/DEPLOY.md](docs/DEPLOY.md).

---

## Built with

React · TypeScript · Vite · Tailwind — FastAPI · SQLAlchemy · PostgreSQL —
a source-pluggable Python ingestion pipeline.

```
frontend/   React SPA. Reads static JSON, or the API.
backend/    FastAPI + SQLAlchemy. Reads the DB, never writes teams.
scraper/    Ingestion. Writes the DB, never talks to the API.
shared/     Pokédex, format legality, learnsets — with provenance.
```

Adding a data source means adding one file under `scraper/champions_ingest/sources/`;
the registry finds it automatically. HTTP sources must declare their access basis
and go through a client that enforces robots.txt and rate limits.

## Sources and credit

| source | teams | how it is read |
|---|---|---|
| [Limitless VGC](https://limitlessvgc.com) | 40,230 | documented public JSON API, no key; advertised 50 req/5 min honoured from response headers |
| [VGCPastes](https://twitter.com/VGCPastes) | 1,138 | their published Google Sheet, via its own CSV export |

A week into M-C, Limitless has still not created an M-C format code — its own
M-C events are filed under `M-B` or `CUSTOM`. Events are therefore matched on
the regulation named in the title as well as the format field. **All 45 M-C
events in this corpus were found that way**, so reading the format field alone
would have returned nothing at all, and would have filed several hundred M-C
teams as M-B. Organisers spell it `M-C`, `MC` and `M/C`, and all three count —
the slash alone was worth 13 teams. [docs/DESIGN.md](docs/DESIGN.md#which-regulation-a-tournament-belongs-to)
has the reasoning and the guards.

**Every team belongs to the player who built it**, and the collections belong to
Limitless and VGCPastes. Every row keeps its author, its source and a link
straight back to the original list, and the UI shows all three.

Sprites come from the [PokeAPI sprite repository](https://github.com/PokeAPI/sprites)
and are Nintendo/Game Freak property. `SPRITE_BASE_URL` points them elsewhere if
you need it to.

## Tests

```bash
.venv/Scripts/python.exe -m pytest
```

85 tests. Unit tests cover name resolution, fingerprinting, the paste parser,
Mega Stone lettering (Absolite vs Absolite Z) and which regulation a tournament
belongs to.
Integration tests assert the property the product cannot get wrong — **no result
may ever be missing a searched Pokémon** — plus checks that catch data which
parses cleanly and is quietly wrong, such as a build attached to the wrong
Pokémon.

## Notes

Regulation M-C facts are sourced, not assumed, and stored with a confidence
marker per rule in `shared/data/formats/reg-mc.json`. Rules the sources disagree
on are recorded and **never enforced** — as is the item clause, which M-C's
sources now agree on but which no code here relies on.

M-C adds 30 Pokémon, 6 Mega Evolutions, 18 items and 12 moves, and removes
nothing. Five sources give five different counts of "new Pokémon" (22, 24, 29,
32, 36) because they count Megas and forms differently; the pool is transcribed
from the one complete published list and cross-checked entry by entry against
the one itemised delta, with both recorded. Champions has no IVs and no
Tera; EVs are Stat Points (66 total, 32 per stat) and the gimmick is Mega
Evolution — the schema follows from that.

Limitless publishes no stat spreads, so most teams have none — 268 of M-C's
3,187 carry one, 780 of M-B's 38,181. Where a team is built identically to a
VGCPastes list that does have one, the spread is shown **attributed to that
list** and never written into the database as if it were the team's own: 135
teams borrow one in M-C, 2,959 in M-B.

Not affiliated with Nintendo, Creatures, Game Freak or The Pokémon Company.
