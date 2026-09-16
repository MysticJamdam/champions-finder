export interface Pokemon {
  id: number;
  slug: string;
  name: string;
  display_name: string;
  base_id: number | null;
  base_slug: string;
  form_slug: string | null;
  dex_no: number;
  sprite_url: string;
  is_mega: boolean;
}

export interface Move {
  id: number;
  name: string;
  slug: string;
}

export interface Item {
  id: number;
  name: string;
  slug: string;
  is_mega_stone: boolean;
}

/** No IVs and no Tera type: Champions has neither. */
export interface Build {
  item: Item | null;
  ability: string | null;
  /** Champions' name for Nature. */
  stat_alignment: string | null;
  /** 0-32 per stat, 66 total. */
  stat_points: Record<string, number> | null;
  /** stat_points came from an identical published list, not this team's source. */
  stat_points_from_reference: boolean;
  moves: Move[];
  notes: string | null;
  extra: Record<string, unknown>;
}

export interface SpreadReference {
  team_id: number;
  source: Source;
  source_url: string | null;
  player_name: string | null;
}

export interface TeamMember {
  slot: number;
  pokemon: Pokemon;
  /** Detail view only — omitted from search rows to keep the payload small. */
  base_pokemon?: Pokemon | null;
  matched: boolean;
  build: Build | null;
}

export interface Source {
  id: number;
  key: string;
  name: string;
  url: string | null;
  is_sample: boolean;
}

/** Just enough of a Format to label the page. */
export interface FormatSummary {
  key: string;
  name: string;
}

/** One selectable regulation, as data/formats.json describes it. */
export interface FormatOption extends FormatSummary {
  starts_on: string | null;
  ends_on: string | null;
  teams: number;
  compositions: number;
}

/** data/formats.json: the regulations this deploy carries. */
export interface FormatIndex {
  /** Key of the regulation the app opens on. */
  default: string;
  /** Newest regulation first. */
  formats: FormatOption[];
}

export interface Format {
  id: number;
  key: string;
  name: string;
  game: string;
  starts_on: string | null;
  ends_on: string | null;
  rules: Record<string, any>;
  provenance: Record<string, any>;
}

export interface TeamSummary {
  id: number;
  name: string | null;
  source: Source;
  source_url: string | null;
  published_on: string | null;
  popularity: number | null;
  player_name: string | null;
  placement: string | null;
  match_count: number;
  searched_count: number;
  members: TeamMember[];
  /** Published teams using this exact six. Usually the real ranking signal. */
  appearances: number;
  also_seen_count: number;
}

export interface TeamDetail extends TeamSummary {
  format: Format;
  species_fingerprint: string;
  build_fingerprint: string;
  spread_reference: SpreadReference | null;
  extra: Record<string, unknown>;
}

export interface TeamSearchResponse {
  query: Pokemon[];
  /** Distinct six-Pokémon compositions matched — the number of rows returned. */
  total: number;
  /** Published source records behind them. Always >= total. */
  total_records: number;
  exact: TeamSummary[];
  partial: TeamSummary[];
  unresolved: string[];
}

export const STAT_ORDER = ["hp", "atk", "def", "spa", "spd", "spe"] as const;
export const STAT_LABELS: Record<string, string> = {
  hp: "HP",
  atk: "Atk",
  def: "Def",
  spa: "SpA",
  spd: "SpD",
  spe: "Spe",
};
/** Stat point limits. Unchanged from Regulation M-B through M-C. */
export const SP_TOTAL_MAX = 66;
export const SP_PER_STAT_MAX = 32;
