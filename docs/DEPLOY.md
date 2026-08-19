# Publishing for free

The site deploys as **static files with no database and no backend**. The corpus
only changes when the scraper runs, so it ships as JSON and the search runs in
the browser.

That is not a compromise for the sake of a free tier — it is the better
architecture here. There is no database to keep awake, no cold start between
typing a Pokémon and seeing the answer, and the app keeps working if your
connection drops mid-battle.

| | size | on the wire |
|---|---|---|
| `reference.json` — the legal pool, items, moves | 0.03 MB | **0.01 MB** |
| `teams.json` — search index, all 27,990 teams | 6.6 MB | **1.19 MB** |
| `builds-*.json` — 64 shards, one fetched per team sheet | 9.7 MB | ~30 KB each |
| sprites | 1.3 MB | cached forever |

First visit downloads about **1.2 MB** and then searches cost no network at all.

Postgres stays exactly where it is. Ingestion, dedup, fingerprints and
loadout-matched spreads all still happen there — it just becomes a build-time
tool rather than serving infrastructure.

---

## Deploy

### 1. Export the data

```bash
docker compose up -d
```

```bash
.venv/Scripts/python.exe scraper/tools/export_static.py
```

Writes `frontend/public/data/`. Takes about 50 seconds for the full corpus.

### 2. Build

```bash
cd frontend && npm install && npm run build
```

Produces `frontend/dist` — the entire site, data included.

### 3. Put it online

Any static host works. Pick one:

**Cloudflare Pages**

```bash
npm i -g wrangler && wrangler pages deploy frontend/dist --project-name champions-finder
```

**Netlify**

```bash
npm i -g netlify-cli && netlify deploy --prod --dir frontend/dist
```

**Vercel**

```bash
npm i -g vercel && vercel deploy --prod frontend/dist
```

**GitHub Pages** — commit the repo, then in Settings → Pages set the source to
GitHub Actions and use a workflow that runs step 2 and publishes `frontend/dist`.
Note Pages serves from a subpath unless you use a custom domain, so set
`base: "/REPO_NAME/"` in `vite.config.ts` first.

All four are free and none needs a database, a server, or a credit card.

---

## Updating

```bash
docker compose up -d
```

```bash
cd scraper && python -m champions_ingest.cli run vgcpastes && python -m champions_ingest.cli run limitless-vgc
```

```bash
.venv/Scripts/python.exe scraper/tools/export_static.py
```

```bash
cd frontend && npm run build
```

Then re-run your deploy command from step 3. Standings and pastes are cached on
disk, so a refresh is minutes rather than a re-scrape.

---

## The API is still there

`VITE_USE_API=true` switches the frontend back to the FastAPI backend, which
serves identical shapes. Keep it for local development against live data, or
deploy it if the app ever needs to reflect the database without a rebuild.

Deploying the API needs a hosted Postgres (Neon's free tier fits the 198 MB
database) and the Vercel config in `vercel.json`; the connection string must be
the **pooled** one, since a serverless function cannot hold a connection pool.
`db.py` detects `-pooler` and switches to `NullPool`.

That path costs you a cold start of roughly a second after idle. The static
build has none, which is why it is the default.

---

## Before you make it public

Two things worth deciding deliberately rather than discovering later.

**The sprites are Nintendo/Game Freak assets.** They ship from your origin. Fan
projects do this routinely and it is generally tolerated, but they are not
yours. `SPRITE_BASE_URL` exists so you can point elsewhere without touching
code — re-export after changing it.

**The team data belongs to the players who built it**, and to Limitless and
VGCPastes for collecting it. Every row keeps its author, its source and a link
back, and the UI surfaces all three — that is the right posture and worth
preserving. Publishing an aggregation of someone else's collection is a
different act from reading it locally, so it is worth telling those sources what
you have built. Both were read through documented public interfaces at the rates
they advertise, which is the part you can point to.

**Check no synthetic data shipped.** The `dev-sample` source is disabled unless
`CHAMPIONS_ALLOW_SAMPLE=1`, but confirm anyway:

```bash
docker exec champions-db psql -U champions -d champions -c "SELECT key, is_sample FROM sources;"
```
