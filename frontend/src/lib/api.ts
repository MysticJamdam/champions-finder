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
import type { Pokemon, TeamDetail, TeamSearchResponse } from "./types";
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
export const fetchPokemonIndex = (): Promise<Pokemon[]> =>
  USE_API ? get<Pokemon[]>("/pokemon") : staticData.fetchPokemonIndex();

export const searchTeams = (
  ids: number[],
  signal?: AbortSignal,
): Promise<TeamSearchResponse> =>
  USE_API
    ? get<TeamSearchResponse>(`/teams/search?pokemon=${ids.join(",")}`, signal)
    : staticData.searchTeams(ids, signal);

export const fetchTeam = (id: number): Promise<TeamDetail> =>
  USE_API ? get<TeamDetail>(`/teams/${id}`) : staticData.fetchTeam(id);
