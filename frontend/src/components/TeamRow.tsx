import { Link, useSearchParams } from "react-router-dom";
import { ExternalLink } from "lucide-react";
import { PokemonSprite } from "./PokemonSprite";
import { cn, formatDate } from "@/lib/utils";
import type { TeamSummary } from "@/lib/types";

/** Usage is the answer to "is this a known team?", so it sets the row's weight. */
function tier(appearances: number): "dominant" | "common" | "seen" | "rare" {
  if (appearances >= 100) return "dominant";
  if (appearances >= 20) return "common";
  if (appearances >= 5) return "seen";
  return "rare";
}

export function TeamRow({ team }: { team: TeamSummary }) {
  // The team sheet is loaded from its own regulation's export, so the link has
  // to say which one — a team id alone does not identify a shard file.
  const [params] = useSearchParams();
  const f = params.get("f");
  const formatQuery = f ? `?f=${encodeURIComponent(f)}` : "";

  const full = team.match_count === team.searched_count && team.searched_count > 0;
  const t = tier(team.appearances);
  const searching = team.searched_count > 0;

  return (
    <li
      className={cn(
        "group relative rounded-lg border bg-base-900/50",
        "transition-colors duration-100",
        // The recurrence count is the product's core signal, so it drives the
        // row's presence rather than sitting in it as another grey number.
        t === "dominant"
          ? "border-accent-500/35 bg-accent-500/[0.055]"
          : "border-base-800 hover:border-base-600",
        "hover:bg-base-850",
      )}
    >
      <Link to={`/team/${team.id}${formatQuery}`} className="block px-3 py-2.5">
        <div className="flex items-center gap-3">
          {/* Usage sits in a fixed gutter so counts line up down the column and
              the drop from 877 to 4 is visible without reading any of them. */}
          <div className="w-[4.25rem] shrink-0 text-right">
            <div
              className={cn(
                "tnum font-mono font-bold leading-none",
                t === "dominant" && "text-[1.75rem] text-accent-400",
                t === "common" && "text-[1.375rem] text-base-100",
                t === "seen" && "text-[1.125rem] text-base-300",
                t === "rare" && "text-base text-base-400",
              )}
            >
              {team.popularity?.toLocaleString() ?? team.appearances}
              <span
                className={cn(
                  "ml-0.5 font-sans font-normal",
                  t === "dominant" ? "text-accent-400/60" : "text-base-500",
                  t === "dominant" ? "text-base" : "text-xs",
                )}
              >
                ×
              </span>
            </div>
            <div className="mt-1 text-[10px] uppercase tracking-[0.12em] text-base-400">
              {team.popularity != null ? "uses" : "lists"}
            </div>
          </div>

          {/* The six sprites are the payload — they read faster than any text. */}
          <div className="flex flex-1 flex-wrap items-center gap-1">
            {team.members.map((m) => (
              <div
                key={m.slot}
                title={m.pokemon.display_name}
                className={cn(
                  "relative rounded-md",
                  m.matched && "bg-match-500/15 ring-1 ring-match-500/60",
                )}
              >
                <PokemonSprite
                  pokemon={m.pokemon}
                  size="md"
                  // Hard contrast, not a gentle tint: at a glance the matched
                  // three should be the only thing in colour.
                  dimmed={searching && !m.matched}
                />
                {m.pokemon.is_mega && (
                  <span className="absolute bottom-0 right-0 rounded bg-mega-500 px-1 font-mono text-[8px] font-bold leading-tight text-white">
                    M
                  </span>
                )}
              </div>
            ))}
          </div>

          {searching && (
            <span
              className={cn(
                "tnum shrink-0 rounded px-2 py-1 font-mono text-xs font-bold",
                full ? "bg-match-500/15 text-match-400" : "bg-base-700/60 text-base-300",
              )}
            >
              {team.match_count}/{team.searched_count}
            </span>
          )}
        </div>

        <div className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 pl-[5.5rem] text-xs text-base-300">
          <span className="truncate font-medium text-base-200">
            {team.name ?? "Untitled team"}
          </span>
          {team.placement && (
            <span className="rounded bg-base-800 px-1.5 py-px font-mono text-[10px] font-semibold text-base-200">
              {team.placement}
            </span>
          )}
          <span className="text-base-600">·</span>
          <span className="inline-flex items-center gap-1">
            {team.source.name}
            {team.source.is_sample && (
              <span className="rounded bg-amber-500/15 px-1 py-px font-mono text-[9px] font-bold uppercase text-amber-400">
                sample
              </span>
            )}
          </span>
          {team.player_name && (
            <>
              <span className="text-base-600">·</span>
              <span>{team.player_name}</span>
            </>
          )}
          <span className="text-base-600">·</span>
          <span className="tnum">{formatDate(team.published_on)}</span>
          {team.also_seen_count > 0 && (
            <>
              <span className="text-base-600">·</span>
              <span className="tnum text-match-400/80">
                +{team.also_seen_count} more
              </span>
            </>
          )}
          {team.source_url && (
            <span
              role="link"
              tabIndex={0}
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                window.open(team.source_url!, "_blank", "noopener,noreferrer");
              }}
              className="ml-auto inline-flex cursor-pointer items-center gap-1 text-base-400 hover:text-accent-400"
            >
              source <ExternalLink className="h-3 w-3" />
            </span>
          )}
        </div>
      </Link>
    </li>
  );
}
