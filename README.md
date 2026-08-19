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

Search `Garchomp · Kingambit · Basculegion` and the top answer is a composition
published **910 times** — matched Pokémon in colour, everything else greyed:

```
910×   Charizard · Basculegion · Kingambit · Floette · Garchomp · Whimsicott   3/3
 88×   Charizard · Garchomp · Kingambit · Sylveon · Aerodactyl · Basculegion   3/3
 49×   Froslass · Sneasler · Basculegion · Dragonite · Garchomp · Kingambit    3/3
```

Open any result for the full team sheet: items, abilities, Stat Alignments, Stat
Points, moves, the in-game **rental code** where one exists, and a link to the
player's original list.

| | |
|---|---|
| Teams | **27,990** |
| Distinct compositions | **11,434** |
| Format | Regulation M-B (17 Jun – 9 Sep 2026) |
| Coverage | every Reg M-B event on Limitless since 20 Jun 2026 |
| Search speed | ~1 ms, no network |

---

## How it works

**No database in production.** The corpus only changes when the scraper runs, so
it ships as ~1.2 MB of gzipped JSON and the search runs in your browser. No
server, no cold start, works offline. Postgres stays a build-time tool.

**Matching is form-exact, with one exception.** Ninetales and Ninetales-Alola are
different sprites at team preview, so they are different searches. Mega Evolution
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

```bash
python -m venv .venv && .venv/Scripts/python.exe -m pip install -e backend -e scraper
```

```bash
cp .env.example .env && .venv/Scripts/python.exe -m champions_api.seeds.load_reference
```

```bash
.venv/Scripts/python.exe scraper/tools/fetch_sprites.py
```

Load real teams — VGCPastes is one request, Limitless takes ~25 minutes the first
time and minutes after that (standings are cached on disk):

```bash
cd scraper && python -m champions_ingest.cli run vgcpastes && python -m champions_ingest.cli run limitless-vgc
```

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
cd scraper && python -m champions_ingest.cli run vgcpastes && python -m champions_ingest.cli run limitless-vgc
```

```bash
python scraper/tools/export_static.py && cd frontend && npm run build
```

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
| [Limitless VGC](https://limitlessvgc.com) | 27,239 | documented public JSON API, no key; advertised 50 req/5 min honoured from response headers |
| [VGCPastes](https://twitter.com/VGCPastes) | 751 | their published Google Sheet, via its own CSV export |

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

61 tests. Unit tests cover name resolution, fingerprinting and the paste parser.
Integration tests assert the property the product cannot get wrong — **no result
may ever be missing a searched Pokémon** — plus checks that catch data which
parses cleanly and is quietly wrong, such as a build attached to the wrong
Pokémon.

## Notes

Regulation M-B facts are sourced, not assumed, and stored with a confidence
marker per rule in `shared/data/formats/reg-mb.json`. Two rules that sources
disagree on are recorded and **never enforced**. Champions has no IVs and no
Tera; EVs are Stat Points (66 total, 32 per stat) and the gimmick is Mega
Evolution — the schema follows from that.

Limitless publishes no stat spreads, so 89% of teams have none. Where a team is
built identically to a VGCPastes list that does have one, the spread is shown
**attributed to that list** and never written into the database as if it were the
team's own.

Not affiliated with Nintendo, Creatures, Game Freak or The Pokémon Company.
