/**
 * Data access for the app.
 *
 * Backed by the static export rather than the HTTP API: the corpus only changes
 * when the scraper runs, so it ships as JSON and the search runs in the browser.
 * No database, no backend, no cold start on the path between typing a Pokemon
 * and seeing the answer.
 *
 * The FastAPI backend still exists and still serves the same shapes — it is
 * what ingestion writes through, and what you would deploy if this ever needs
 * live data instead of a snapshot. `VITE_USE_API=true` switches to it.
 *
 * Regenerate the static data with:
 *   python scraper/tools/export_static.py
 */
import type {
  FormatIndex,
  FormatOption,
  Pokemon,
  TeamDetail,
  TeamSearchResponse,
} from "./types";
import * as staticData from "./staticData";

const USE_API = import.meta.env.VITE_USE_API === "true";
const BASE = "/api";

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { signal });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json() as Promise<T>;
}

/**
 * The entire legal Pokemon pool, loaded once.
 *
 * This is what makes autocomplete instant: the pool is small enough to hold in
 * memory and filter locally, so typing costs no network round-trips at all.
 */
export const fetchPokemonIndex = (format: string): Promise<Pokemon[]> =>
  USE_API
    ? get<Pokemon[]>(`/pokemon?format=${format}`)
    : staticData.fetchPokemonIndex(format);

/**
 * The regulations on offer, and which one to open on. Read from the data rather
 * than written into the UI, so a new regulation is a scraper run and an export
 * — not a code change.
 *
 * Against the API the list comes from the database, which orders newest first
 * and has no notion of a default, so the newest one is it.
 */
export const fetchFormats = (): Promise<FormatIndex> =>
  USE_API
    ? get<FormatOption[]>("/formats").then((formats) => ({
        default: formats[0]?.key ?? "",
        formats,
      }))
    : staticData.fetchFormats();

export const searchTeams = (
  format: string,
  ids: number[],
  signal?: AbortSignal,
): Promise<TeamSearchResponse> =>
  USE_API
    ? get<TeamSearchResponse>(
        `/teams/search?pokemon=${ids.join(",")}&format=${format}`,
        signal,
      )
    : staticData.searchTeams(format, ids, signal);

export const fetchTeam = (format: string, id: number): Promise<TeamDetail> =>
  USE_API ? get<TeamDetail>(`/teams/${id}`) : staticData.fetchTeam(format, id);
