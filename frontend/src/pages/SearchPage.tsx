import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { PokemonCombobox } from "@/components/PokemonCombobox";
import { SelectedChips } from "@/components/SelectedChips";
import { TeamRow } from "@/components/TeamRow";
import { fetchPokemonIndex, searchTeams } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { Pokemon } from "@/lib/types";

export function SearchPage() {
  const [params, setParams] = useSearchParams();

  // Selection lives in the URL: back/forward work, results are shareable, and
  // a reload restores the search without a round-trip to rebuild state.
  const slugs = useMemo(
    () => (params.get("p") ?? "").split(",").filter(Boolean),
    [params],
  );

  const { data: pool = [], isLoading: poolLoading } = useQuery({
    queryKey: ["pokemon-index"],
    queryFn: fetchPokemonIndex,
    staleTime: Infinity,
    gcTime: Infinity,
  });

  const bySlug = useMemo(() => new Map(pool.map((p) => [p.slug, p])), [pool]);
  const selected = useMemo(
    () => slugs.map((s) => bySlug.get(s)).filter((p): p is Pokemon => Boolean(p)),
    [slugs, bySlug],
  );

  const setSelected = useCallback(
    (next: Pokemon[]) => {
      const value = next.map((p) => p.slug).join(",");
      setParams(value ? { p: value } : {}, { replace: false });
    },
    [setParams],
  );

  const ids = selected.map((p) => p.id);

  // Fires the moment a chip is added — there is no Search button. The previous
  // result set stays on screen while the next loads so the list never blanks.
  const { data, isFetching, isError, isPlaceholderData } = useQuery({
    queryKey: ["teams", ids],
    queryFn: ({ signal }) => searchTeams(ids, signal),
    enabled: ids.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60 * 1000,
  });

  // `keepPreviousData` keeps the list from blanking between searches, but the
  // data on screen then belongs to the *previous* selection. Left unmarked it
  // reads as the answer to the new one — add a Pokemon, or remove one, and the
  // old count and old rows sit there looking authoritative. Anything derived
  // from the query is therefore treated as provisional until it settles.
  const stale = isPlaceholderData || (isFetching && !data);

  const showPartial = data && !stale && data.exact.length === 0 && data.partial.length > 0;

  return (
    <div className="mx-auto w-full max-w-4xl px-4 pb-24 pt-10 sm:pt-16">
      <header className="mb-5 flex items-baseline justify-between gap-4">
        <div>
          <h1 className="text-[1.75rem] font-extrabold leading-none tracking-[-0.035em] text-base-100">
            Champions
            <span className="text-accent-500">.</span>
            <span className="text-base-500">finder</span>
          </h1>
          <p className="mt-1.5 text-sm text-base-300">
            Type what you can see at team preview. Finds published teams with{" "}
            <span className="font-semibold text-base-100">all</span> of them.
          </p>
        </div>
        <span className="hidden shrink-0 rounded border border-base-800 px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-base-400 sm:block">
          Reg M-B
        </span>
      </header>

      <PokemonCombobox
        pool={pool}
        selected={selected}
        disabled={poolLoading}
        onSelect={(p) => setSelected([...selected, p])}
        onRemoveLast={() => setSelected(selected.slice(0, -1))}
      />

      {selected.length > 0 && (
        <div className="mt-3">
          <SelectedChips
            selected={selected}
            onRemove={(p) => setSelected(selected.filter((x) => x.id !== p.id))}
            onClear={() => setSelected([])}
          />
        </div>
      )}

      {selected.length >= 6 && (
        <p className="mt-2 text-xs text-base-400">
          A team is six Pokémon — that's all of them.
        </p>
      )}

      {ids.length > 0 && (
        <div className="mt-7">
          <div className="mb-3 flex items-baseline justify-between border-b border-base-800 pb-2">
            <h2 className="flex items-baseline gap-2">
              {isError ? (
                <span className="text-accent-400">Search failed</span>
              ) : stale ? (
                // The count belongs to the previous selection, so it is not
                // asserted as this one's answer.
                <span className="text-sm text-base-300">
                  Searching {selected.length} Pokémon…
                </span>
              ) : (
                <>
                  <span className="tnum font-mono text-[1.75rem] font-bold leading-none tracking-tight text-base-100">
                    {data?.total ?? 0}
                  </span>
                  <span className="text-sm text-base-400">
                    matching team{data?.total === 1 ? "" : "s"}
                  </span>
                  {/* One row per distinct six. When the same composition was
                      published many times over, say so rather than repeating
                      the row dozens of times. */}
                  {data && data.total_records > data.total && (
                    <span className="tnum text-xs text-base-400">
                      from {data.total_records.toLocaleString()} lists
                    </span>
                  )}
                </>
              )}
            </h2>
          </div>

          {data?.unresolved.length ? (
            <div className="mb-3 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs text-amber-200/90">
              <AlertTriangle className="mt-px h-4 w-4 shrink-0" />
              <span>
                Not recognised in this format:{" "}
                <span className="font-mono">{data.unresolved.join(", ")}</span>
              </span>
            </div>
          ) : null}

          {data && data.exact.length > 0 && (
            // Dimmed and inert while stale: still visible so the list does not
            // blank out, but plainly not the current answer and not clickable
            // into a team that may not be in the new result set.
            <ul
              className={cn(
                "space-y-1.5",
                stale && "pointer-events-none opacity-40",
              )}
              aria-busy={stale}
            >
              {data.exact.map((t) => (
                <TeamRow key={t.id} team={t} />
              ))}
            </ul>
          )}

          {data && data.exact.length === 0 && !isFetching && !stale && (
            <div className="rounded-xl border border-base-800 bg-base-900/40 px-4 py-6 text-center">
              <p className="text-sm text-base-300">
                No known team contains all {selected.length} of those.
              </p>
              <p className="mt-1 text-xs text-base-400">
                Either it isn't a published team, or one of them is misidentified.
              </p>
            </div>
          )}

          {showPartial && (
            <div className="mt-6">
              <h3 className="mb-2 text-xs uppercase tracking-wide text-base-400">
                Teams containing some of them
              </h3>
              <ul className="space-y-1.5 opacity-90">
                {data!.partial.map((t) => (
                  <TeamRow key={t.id} team={t} />
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {ids.length === 0 && !poolLoading && (
        <p className="mt-8 text-center text-xs text-base-400">
          {pool.length} Pokémon legal in this format · press{" "}
          <kbd className="rounded border border-base-700 px-1 font-mono">/</kbd> to
          focus
        </p>
      )}
    </div>
  );
}
