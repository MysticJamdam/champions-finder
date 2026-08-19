import { cn } from "@/lib/utils";
import type { Pokemon } from "@/lib/types";

const SIZES = {
  sm: "h-8 w-8",
  md: "h-12 w-12",
  lg: "h-16 w-16",
  xl: "h-20 w-20",
} as const;

export function PokemonSprite({
  pokemon,
  size = "md",
  className,
  dimmed = false,
}: {
  pokemon: Pokemon;
  size?: keyof typeof SIZES;
  className?: string;
  dimmed?: boolean;
}) {
  return (
    <img
      src={pokemon.sprite_url}
      alt={pokemon.display_name}
      width={96}
      height={96}
      // Sprites are the densest information on the page and there can be
      // hundreds on screen; decoding them off the main thread keeps scrolling
      // smooth while results stream in.
      loading="lazy"
      decoding="async"
      draggable={false}
      className={cn(
        "sprite shrink-0 select-none object-contain",
        SIZES[size],
        // Near-monochrome, not merely faded. During team preview the matched
        // Pokemon must be the only coloured things in the row.
        dimmed && "opacity-30 grayscale-[0.85] contrast-75",
        className,
      )}
    />
  );
}
