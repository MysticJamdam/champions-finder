import { useEffect, useMemo, useRef, useState } from "react";
import { Search } from "lucide-react";
import { PokemonSprite } from "./PokemonSprite";
import { cn, squash } from "@/lib/utils";
import type { Pokemon } from "@/lib/types";

const MAX_RESULTS = 8;

/**
 * Ranks the local index against the query.
 *
 * Runs synchronously on every keystroke against all 224 legal Pokemon — no
 * debounce, no request, no loading state. At this size the filter is far
 * cheaper than a round-trip would be, which is the entire reason the index is
 * fetched up front.
 */
function rank(pool: Pokemon[], query: string, excluded: Set<number>): Pokemon[] {
  const needle = squash(query);
  if (!needle) return [];

  const scored: Array<{ p: Pokemon; score: number }> = [];
  for (const p of pool) {
    if (excluded.has(p.id)) continue;

    const display = squash(p.display_name);
    const slug = squash(p.slug);

    let score: number;
    if (display === needle || slug === needle) score = 0;
    else if (display.startsWith(needle)) score = 1;
    else if (slug.startsWith(needle)) score = 2;
    // "metagross" should still surface Mega Metagross, just below the base form.
    else if (display.includes(needle) || slug.includes(needle)) score = 3;
    else continue;

    // Base forms outrank their Megas: team preview shows the base species.
    if (p.is_mega) score += 0.5;
    scored.push({ p, score });
  }

  scored.sort((a, b) => a.score - b.score || a.p.dex_no - b.p.dex_no);
  return scored.slice(0, MAX_RESULTS).map((s) => s.p);
}

export function PokemonCombobox({
  pool,
  selected,
  onSelect,
  onRemoveLast,
  disabled,
}: {
  pool: Pokemon[];
  selected: Pokemon[];
  onSelect: (p: Pokemon) => void;
  onRemoveLast: () => void;
  disabled?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const excluded = useMemo(() => new Set(selected.map((p) => p.id)), [selected]);
  const results = useMemo(() => rank(pool, query, excluded), [pool, query, excluded]);

  useEffect(() => setActive(0), [query]);

  // "/" focuses search from anywhere — this app is used mid-battle with a
  // timer running, so reaching for the mouse is a real cost.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "/" && document.activeElement !== inputRef.current) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    listRef.current?.children[active]?.scrollIntoView({ block: "nearest" });
  }, [active]);

  function choose(p: Pokemon) {
    onSelect(p);
    setQuery("");
    setActive(0);
    inputRef.current?.focus();
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Backspace" && !query && selected.length) {
      onRemoveLast();
      return;
    }
    if (!results.length) return;

    switch (e.key) {
      case "ArrowDown":
        e.preventDefault();
        setActive((i) => (i + 1) % results.length);
        break;
      case "ArrowUp":
        e.preventDefault();
        setActive((i) => (i - 1 + results.length) % results.length);
        break;
      case "Enter":
      case "Tab":
        e.preventDefault();
        choose(results[active]);
        break;
      case "Escape":
        setQuery("");
        break;
    }
  }

  const open = results.length > 0 && query.length > 0;

  return (
    <div className="relative">
      {/* The search field is the page. It gets the largest type, the strongest
          border and the only lit surface, because everything else on screen is
          a consequence of what goes in here. */}
      <div
        className={cn(
          "flex items-center gap-3 rounded-xl border bg-base-900 px-4",
          "border-base-700 focus-within:border-accent-500",
          "shadow-[0_1px_0_0_rgba(255,255,255,0.04)_inset,0_8px_24px_-12px_rgba(0,0,0,0.9)]",
          "focus-within:shadow-[0_0_0_4px_rgba(244,45,96,0.14),0_8px_24px_-12px_rgba(0,0,0,0.9)]",
        )}
      >
        <Search className="h-5 w-5 shrink-0 text-base-500" aria-hidden />
        <input
          ref={inputRef}
          value={query}
          disabled={disabled}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={
            selected.length
              ? "Add another…"
              : "Type a Pokémon you can see — Incineroar, Gholdengo…"
          }
          className="w-full bg-transparent py-[1.15rem] text-xl font-medium tracking-tight outline-none placeholder:font-normal placeholder:text-base-400 disabled:opacity-50"
          role="combobox"
          aria-expanded={open}
          aria-controls="pokemon-listbox"
          aria-autocomplete="list"
          autoFocus
          autoComplete="off"
          spellCheck={false}
        />
        {!query && (
          <kbd className="hidden shrink-0 rounded border border-base-700 px-1.5 py-0.5 font-mono text-[11px] text-base-400 sm:block">
            /
          </kbd>
        )}
      </div>

      {open && (
        <ul
          ref={listRef}
          id="pokemon-listbox"
          role="listbox"
          className="absolute z-30 mt-1.5 max-h-80 w-full overflow-y-auto rounded-xl border border-base-700 bg-base-850 py-1 shadow-2xl shadow-black/60"
        >
          {results.map((p, i) => (
            <li key={p.id} role="option" aria-selected={i === active}>
              <button
                type="button"
                // mousedown, not click: click fires after blur and the input
                // would lose focus between selections.
                onMouseDown={(e) => {
                  e.preventDefault();
                  choose(p);
                }}
                onMouseEnter={() => setActive(i)}
                className={cn(
                  "flex w-full items-center gap-3 px-3 py-1.5 text-left",
                  i === active ? "bg-accent-500/15" : "bg-transparent",
                )}
              >
                <PokemonSprite pokemon={p} size="sm" />
                <span className="flex-1 truncate text-[15px]">{p.display_name}</span>
                {p.is_mega && (
                  <span className="rounded bg-mega-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-mega-400">
                    Mega
                  </span>
                )}
                <span className="font-mono text-xs text-base-400">
                  #{String(p.dex_no).padStart(4, "0")}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
