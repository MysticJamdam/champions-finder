/**
 * Client-side data layer over the static export.
 *
 * The corpus changes only when the scraper runs, so it ships as JSON and the
 * search runs locally. That removes the database, the API and their cold starts
 * from the request path entirely — a search costs no network at all once the
 * index is loaded, which matters most in the situation this app exists for.
 *
 * Each regulation is a separate corpus in its own directory, loaded on demand:
 * opening the app fetches one regulation's index, and the other is fetched only
 * if the user switches to it.
 *
 * The matching rules mirror the server exactly (see backend search.py):
 * matching is form-exact because every form is a distinct sprite at team
 * preview, with Mega Evolution the one exception, because it happens during the
 * battle rather than before it.
 */
import type {
  Build,
  FormatIndex,
  FormatSummary,
  Item,
  Move,
  Pokemon,
  Source,
  TeamDetail,
  TeamMember,
  TeamSummary,
  TeamSearchResponse,
} from "./types";

const DATA = "/data";

const dataUrl = (format: string, file: string) => `${DATA}/${format}/${file}`;
const PAGE = 25;

// Column order of a row in teams.json. Positional to keep the file small —
// 28k teams of named keys would roughly triple it.
const T = {
  id: 0,
  baseIds: 1,
  formIds: 2,
  speciesCount: 3,
  popularity: 4,
  name: 5,
  player: 6,
  placement: 7,
  date: 8,
  sourceId: 9,
  sourceUrl: 10,
  fingerprint: 11,
} as const;
type Row = [
  number, number[], number[], number, number | null,
  string, string, string, string, number, string, string,
];

interface Reference {
  format: { key: string; name: string; starts_on: string | null; ends_on: string | null };
  sprite_base: string;
  pokemon: [number, string, string, number, number, number, number][];
  items: Record<string, [string, number]>;
  moves: Record<string, string>;
  sources: Record<string, [string, string, number]>;
  shards: number;
}

interface Bundle {
  reference: Reference;
  rows: Row[];
  byId: Map<number, Row>;
  pokemon: Map<number, Pokemon>;
  pokemonList: Pokemon[];
  /** base species id -> its Mega forms, for expanding a base-species pick. */
  megasByBase: Map<number, number[]>;
  sources: Map<number, Source>;
  items: Map<number, Item>;
  moves: Map<number, Move>;
}

/** One bundle per regulation, so switching back costs nothing. */
const bundles = new Map<string, Promise<Bundle>>();
let formatIndexPromise: Promise<FormatIndex> | null = null;

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, { signal });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText} for ${path}`);
  return res.json() as Promise<T>;
}

/**
 * The regulations this deploy carries, and which one to open on.
 *
 * Read from the export rather than hardcoded, so adding next regulation is a
 * scraper run and an export — the UI learns about it from the data.
 */
export function fetchFormats(): Promise<FormatIndex> {
  if (!formatIndexPromise) formatIndexPromise = getJson<FormatIndex>(`${DATA}/formats.json`);
  return formatIndexPromise;
}

/** Loaded once per regulation per session; the files are immutable per deploy. */
export function loadBundle(format: string): Promise<Bundle> {
  const cached = bundles.get(format);
  if (cached) return cached;
  const promise = (async () => {
    const [reference, rows] = await Promise.all([
      getJson<Reference>(dataUrl(format, "reference.json")),
      getJson<Row[]>(dataUrl(format, "teams.json")),
    ]);

    const pokemon = new Map<number, Pokemon>();
    const pokemonList: Pokemon[] = [];
    const megasByBase = new Map<number, number[]>();

    for (const [id, slug, display, baseId, dexNo, spriteId, isMega] of reference.pokemon) {
      const p: Pokemon = {
        id,
        slug,
        name: display,
        display_name: display,
        base_id: baseId,
        base_slug: "",
        form_slug: null,
        dex_no: dexNo,
        sprite_url: `${reference.sprite_base}/${spriteId}.png`,
        is_mega: Boolean(isMega),
      };
      pokemon.set(id, p);
      pokemonList.push(p);
      if (isMega) {
        const list = megasByBase.get(baseId) ?? [];
        list.push(id);
        megasByBase.set(baseId, list);
      }
    }
    // base_slug is only used to group forms in the UI; derive it once here.
    for (const p of pokemonList) p.base_slug = pokemon.get(p.base_id ?? p.id)?.slug ?? p.slug;

    return {
      reference,
      rows,
      byId: new Map(rows.map((r) => [r[T.id], r])),
      pokemon,
      pokemonList,
      megasByBase,
      sources: new Map(
        Object.entries(reference.sources).map(([id, [key, name, isSample]]) => [
          Number(id),
          { id: Number(id), key, name, url: null, is_sample: Boolean(isSample) },
        ]),
      ),
      items: new Map(
        Object.entries(reference.items).map(([id, [name, isStone]]) => [
          Number(id),
          { id: Number(id), name, slug: "", is_mega_stone: Boolean(isStone) },
        ]),
      ),
      moves: new Map(
        Object.entries(reference.moves).map(([id, name]) => [
          Number(id),
          { id: Number(id), name, slug: "" },
        ]),
      ),
    };
  })();
  bundles.set(format, promise);
  return promise;
}

/** The regulation as its own export records it. */
export async function fetchFormat(format: string): Promise<FormatSummary> {
  const b = await loadBundle(format);
  return { key: b.reference.format.key, name: b.reference.format.name };
}

export async function fetchPokemonIndex(format: string): Promise<Pokemon[]> {
  return (await loadBundle(format)).pokemonList;
}

/**
 * The forms each picked Pokemon may match.
 *
 * A base pick also accepts its Megas, because at team preview the Mega has not
 * happened yet. Every other form matches only itself.
 */
function termSets(b: Bundle, picks: Pokemon[]): number[][] {
  return picks.map((p) =>
    p.is_mega ? [p.id] : [p.id, ...(b.megasByBase.get(p.base_id ?? p.id) ?? [])],
  );
}

function member(b: Bundle, pokemonId: number, matched: Set<number>): TeamMember {
  const p = b.pokemon.get(pokemonId);
  return {
    slot: 0,
    pokemon: p ?? {
      id: pokemonId, slug: "?", name: "?", display_name: "?", base_id: null,
      base_slug: "", form_slug: null, dex_no: 0, sprite_url: "", is_mega: false,
    },
    matched: matched.has(pokemonId),
    build: null,
  };
}

function summary(b: Bundle, row: Row, matched: Set<number>, searched: number): TeamSummary {
  const src = b.sources.get(row[T.sourceId]);
  return {
    id: row[T.id],
    name: row[T.name] || null,
    source: src ?? { id: 0, key: "?", name: "Unknown", url: null, is_sample: false },
    source_url: row[T.sourceUrl] || null,
    published_on: row[T.date] || null,
    popularity: row[T.popularity],
    player_name: row[T.player] || null,
    placement: row[T.placement] || null,
    match_count: row[T.formIds].filter((id) => matched.has(id)).length,
    searched_count: searched,
    members: row[T.formIds].map((id, i) => ({ ...member(b, id, matched), slot: i + 1 })),
    appearances: row[T.speciesCount],
    also_seen_count: Math.max(0, row[T.speciesCount] - 1),
  };
}

/** popularity desc, then recurrence, then recency — same order as the server. */
function rank(a: Row, z: Row): number {
  const ap = a[T.popularity], zp = z[T.popularity];
  if (ap !== zp) {
    if (ap == null) return 1;
    if (zp == null) return -1;
    return zp - ap;
  }
  if (a[T.speciesCount] !== z[T.speciesCount]) return z[T.speciesCount] - a[T.speciesCount];
  if (a[T.date] !== z[T.date]) return a[T.date] < z[T.date] ? 1 : -1;
  return z[T.id] - a[T.id];
}

export async function searchTeams(
  format: string,
  ids: number[],
  signal?: AbortSignal,
): Promise<TeamSearchResponse> {
  const b = await loadBundle(format);
  if (signal?.aborted) throw new DOMException("aborted", "AbortError");

  const picks = ids.map((id) => b.pokemon.get(id)).filter((p): p is Pokemon => Boolean(p));
  if (!picks.length) {
    return { query: [], total: 0, total_records: 0, exact: [], partial: [], unresolved: [] };
  }

  const sets = termSets(b, picks);
  const matched = new Set(sets.flat());

  // A team qualifies when it contains an acceptable form of every pick.
  const hits: Row[] = [];
  for (const row of b.rows) {
    const forms = row[T.formIds];
    let ok = true;
    for (const set of sets) {
      let found = false;
      for (const id of set) {
        if (forms.includes(id)) { found = true; break; }
      }
      if (!found) { ok = false; break; }
    }
    if (ok) hits.push(row);
  }

  // One row per distinct six, represented by its best-evidenced record.
  const best = new Map<string, Row>();
  for (const row of hits) {
    const key = row[T.fingerprint];
    const cur = best.get(key);
    if (!cur || rank(row, cur) < 0) best.set(key, row);
  }
  const compositions = [...best.values()].sort(rank);

  const response: TeamSearchResponse = {
    query: picks,
    total: compositions.length,
    total_records: hits.length,
    exact: compositions.slice(0, PAGE).map((r) => summary(b, r, matched, picks.length)),
    partial: [],
    unresolved: [],
  };

  // Only when nothing matches exactly: teams containing some of them, ranked by
  // how many. Never mixed into `exact`.
  if (!compositions.length && picks.length >= 2) {
    const baseWanted = new Set(picks.map((p) => p.base_id ?? p.id));
    const scored: Array<{ row: Row; overlap: number }> = [];
    for (const row of b.rows) {
      let overlap = 0;
      for (const id of row[T.baseIds]) if (baseWanted.has(id)) overlap++;
      if (overlap) scored.push({ row, overlap });
    }
    scored.sort((x, y) => y.overlap - x.overlap || rank(x.row, y.row));
    const seen = new Set<string>();
    const out: Row[] = [];
    for (const { row } of scored) {
      if (seen.has(row[T.fingerprint])) continue;
      seen.add(row[T.fingerprint]);
      out.push(row);
      if (out.length >= 20) break;
    }
    response.partial = out.map((r) => summary(b, r, matched, picks.length));
  }

  return response;
}

interface ShardEntry {
  m: [number, number | null, string, string, Record<string, number> | null, number[]][];
  rental?: string;
  ref?: { slots: Record<string, Record<string, number>>; team_id: number; source_id: number; player: string };
}

// Keyed by regulation as well as shard number: team ids are unique across the
// whole corpus, but each regulation ships its own set of shard files.
const shardCache = new Map<string, Promise<Record<string, ShardEntry>>>();

function loadShard(format: string, id: number, shards: number) {
  const n = ((id % shards) + shards) % shards;
  const key = `${format}:${n}`;
  let p = shardCache.get(key);
  if (!p) {
    p = getJson<Record<string, ShardEntry>>(dataUrl(format, `builds-${n}.json`));
    shardCache.set(key, p);
  }
  return p;
}

export async function fetchTeam(format: string, id: number): Promise<TeamDetail> {
  const b = await loadBundle(format);
  const row = b.byId.get(id);
  if (!row) throw new Error(`Team ${id} not found`);
  const shard = await loadShard(format, id, b.reference.shards);
  const entry = shard[String(id)];
  if (!entry) throw new Error(`Team ${id} has no build detail`);

  const base = summary(b, row, new Set(), 0);
  const borrowed = entry.ref;

  const members: TeamMember[] = entry.m.map((m, i) => {
    const [pokemonId, itemId, ability, alignment, statPoints, moveIds] = m;
    const fromRef = borrowed?.slots?.[String(i + 1)];
    const build: Build = {
      item: itemId != null ? (b.items.get(itemId) ?? null) : null,
      ability: ability || null,
      stat_alignment: alignment || null,
      stat_points: statPoints ?? fromRef ?? null,
      // Flagged so the UI can say the spread came from a matching list rather
      // than from this team's own source.
      stat_points_from_reference: !statPoints && Boolean(fromRef),
      moves: moveIds.map((mid) => b.moves.get(mid)).filter((x): x is Move => Boolean(x)),
      notes: null,
      extra: {},
    };
    return {
      slot: i + 1,
      pokemon: b.pokemon.get(pokemonId) ?? base.members[i].pokemon,
      matched: false,
      build,
    };
  });

  const refSource = borrowed ? b.sources.get(borrowed.source_id) : undefined;

  return {
    ...base,
    members,
    format: {
      id: 0,
      key: b.reference.format.key,
      name: b.reference.format.name,
      game: "Pokemon Champions",
      starts_on: b.reference.format.starts_on,
      ends_on: b.reference.format.ends_on,
      rules: {},
      provenance: {},
    },
    species_fingerprint: row[T.fingerprint],
    build_fingerprint: "",
    spread_reference:
      borrowed && refSource
        ? {
            team_id: borrowed.team_id,
            source: refSource,
            source_url: null,
            player_name: borrowed.player || null,
          }
        : null,
    extra: entry.rental ? { rental_code: entry.rental } : {},
  };
}
