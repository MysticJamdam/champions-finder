import { X } from "lucide-react";
import { PokemonSprite } from "./PokemonSprite";
import type { Pokemon } from "@/lib/types";

export function SelectedChips({
  selected,
  onRemove,
  onClear,
}: {
  selected: Pokemon[];
  onRemove: (p: Pokemon) => void;
  onClear: () => void;
}) {
  if (!selected.length) return null;

  return (
    <div className="flex flex-wrap items-center gap-2">
      {selected.map((p) => (
        <button
          key={p.id}
          type="button"
          onClick={() => onRemove(p)}
          title={`Remove ${p.display_name}`}
          className="group flex items-center gap-1.5 rounded-lg border border-accent-500/45 bg-accent-500/[0.12] py-1 pl-1 pr-2 text-sm shadow-[0_1px_0_0_rgba(255,255,255,0.05)_inset] hover:border-accent-500 hover:bg-accent-500/20"
        >
          <PokemonSprite pokemon={p} size="md" className="-my-0.5" />
          <span className="font-semibold tracking-tight">{p.display_name}</span>
          {p.is_mega && (
            <span className="rounded bg-mega-500/25 px-1 font-mono text-[9px] font-bold uppercase text-mega-400">
              M
            </span>
          )}
          <X className="h-3.5 w-3.5 text-base-500 group-hover:text-base-100" />
        </button>
      ))}
      {selected.length > 1 && (
        <button
          type="button"
          onClick={onClear}
          className="ml-1 text-xs text-base-400 underline-offset-2 hover:text-base-300 hover:underline"
        >
          clear all
        </button>
      )}
    </div>
  );
}
