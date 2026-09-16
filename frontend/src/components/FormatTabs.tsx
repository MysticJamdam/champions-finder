import { cn } from "@/lib/utils";
import type { FormatOption } from "@/lib/types";

/** "Regulation M-C" -> "Reg M-C". The full name is on the tooltip. */
export const shortFormatName = (name: string) => name.replace(/^Regulation /, "Reg ");

function period(f: FormatOption): string {
  const fmt = (d: string | null) =>
    d ? new Date(`${d}T00:00:00Z`).toLocaleDateString(undefined, {
      day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
    }) : "?";
  return `${fmt(f.starts_on)} – ${fmt(f.ends_on)}`;
}

/**
 * Regulation switcher.
 *
 * Rendered as tabs rather than a dropdown because there are only ever a couple
 * of live regulations and the current one should be readable without a click —
 * it changes what every number on the page means.
 *
 * With a single regulation there is nothing to switch between, so it degrades
 * to the plain label it used to be.
 */
export function FormatTabs({
  formats,
  active,
  onSelect,
}: {
  formats: FormatOption[];
  active: string | null;
  onSelect: (key: string) => void;
}) {
  if (!formats.length) return null;

  const label = "shrink-0 rounded border border-base-800 font-mono text-[10px] uppercase tracking-wider";

  if (formats.length === 1) {
    return (
      <span className={cn(label, "hidden px-2 py-1 text-base-400 sm:block")}>
        {shortFormatName(formats[0].name)}
      </span>
    );
  }

  return (
    <div role="tablist" aria-label="Regulation" className={cn(label, "flex overflow-hidden")}>
      {formats.map((f) => {
        const selected = f.key === active;
        return (
          <button
            key={f.key}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onSelect(f.key)}
            title={`${f.name} · ${period(f)} · ${f.teams.toLocaleString()} teams`}
            className={cn(
              "px-2.5 py-1 transition-colors",
              selected
                ? "bg-base-800 text-base-100"
                : "text-base-400 hover:bg-base-800/40 hover:text-base-200",
            )}
          >
            {shortFormatName(f.name)}
          </button>
        );
      })}
    </div>
  );
}
