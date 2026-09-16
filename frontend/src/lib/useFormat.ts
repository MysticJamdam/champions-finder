/**
 * Which regulation the page is showing.
 *
 * It lives in the URL alongside the selection, so a shared link carries the
 * regulation it was searched in. Two regulations are genuinely different
 * corpora — different legal pools, different metas — and the same six Pokemon
 * mean different things in each, so a link that lost the regulation would point
 * at the wrong answer rather than at a slightly stale one.
 *
 * A bare URL with no `f` resolves to the deploy's default (the current
 * regulation). The parameter is written only once the user picks a regulation,
 * which keeps the common URL clean while making a deliberate choice explicit.
 */
import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { fetchFormats } from "@/lib/api";
import type { FormatOption } from "@/lib/types";

export interface FormatSelection {
  /** Null until the index has loaded — queries keyed on it should wait. */
  format: string | null;
  formats: FormatOption[];
  current: FormatOption | null;
  setFormat: (key: string) => void;
  isLoading: boolean;
}

export function useFormat(): FormatSelection {
  const [params, setParams] = useSearchParams();
  const { data: index, isLoading } = useQuery({
    queryKey: ["formats"],
    queryFn: fetchFormats,
    staleTime: Infinity,
    gcTime: Infinity,
  });

  const requested = params.get("f");
  // An unknown key in the URL falls back to the default rather than erroring:
  // a regulation can disappear from a deploy, and an old link should still
  // land somewhere useful.
  const known = index?.formats.some((f) => f.key === requested) ? requested : null;
  const format = known ?? index?.default ?? null;

  const setFormat = useCallback(
    (key: string) => {
      const next = new URLSearchParams(params);
      next.set("f", key);
      // The selection is kept: it is spelled in slugs, which mean the same
      // thing in every regulation. Picks that are not legal in the new one are
      // reported rather than deleted, so switching back restores the search.
      setParams(next, { replace: false });
    },
    [params, setParams],
  );

  return {
    format,
    formats: index?.formats ?? [],
    current: index?.formats.find((f) => f.key === format) ?? null,
    setFormat,
    isLoading,
  };
}
