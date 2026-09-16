import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { PokemonSprite } from "@/components/PokemonSprite";
import { fetchTeam } from "@/lib/api";
import { useFormat } from "@/lib/useFormat";
import { cn, formatDate } from "@/lib/utils";
import {
  SP_PER_STAT_MAX,
  SP_TOTAL_MAX,
  STAT_LABELS,
  STAT_ORDER,
  type TeamMember,
} from "@/lib/types";

export function TeamPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { format, current } = useFormat();
  const { data: team, isLoading, isError } = useQuery({
    queryKey: ["team", format, id],
    queryFn: () => fetchTeam(format!, Number(id)),
    enabled: Boolean(id) && Boolean(format),
  });

  if (isLoading) {
    return <div className="p-10 text-center text-sm text-base-400">Loading…</div>;
  }
  if (isError || !team) {
    // Naming the regulation matters: each ships its own corpus, so a team from
    // one is genuinely absent from the other rather than missing outright.
    return (
      <div className="p-10 text-center text-sm text-accent-400">
        Team not found{current ? ` in ${current.name}` : ""}.
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-5xl px-4 pb-24 pt-8">
      {/* history.back() rather than a link to "/": it preserves the search the
          user came from, which is the whole point of putting it in the URL. */}
      <button
        type="button"
        onClick={() => navigate(-1)}
        className="inline-flex items-center gap-1.5 text-xs text-base-400 hover:text-base-100"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back to search
      </button>

      <header className="mt-4 border-b border-base-800 pb-4">
        {/* Six sprites at full size, before any metadata: the team is the
            headline, and it is recognisable faster than its name is readable. */}
        <div className="mb-3 flex flex-wrap items-center gap-1.5">
          {team.members.map((m) => (
            <div key={m.slot} className="relative" title={m.pokemon.display_name}>
              <PokemonSprite pokemon={m.pokemon} size="lg" />
              {m.pokemon.is_mega && (
                <span className="absolute bottom-0 right-0 rounded bg-mega-500 px-1 font-mono text-[8px] font-bold leading-tight text-white">
                  M
                </span>
              )}
            </div>
          ))}
        </div>
        <h1 className="text-[1.5rem] font-bold leading-tight tracking-[-0.025em]">
          {team.name ?? "Untitled team"}
        </h1>
        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-base-400">
          <Field label="Format" value={team.format.name} />
          <Field label="Source" value={team.source.name} />
          {team.player_name && <Field label="Player" value={team.player_name} />}
          {team.placement && <Field label="Placement" value={team.placement} />}
          <Field label="Date" value={formatDate(team.published_on)} />
          {team.popularity != null ? (
            <Field label="Popularity" value={`${team.popularity.toLocaleString()} uses`} />
          ) : (
            <Field
              label="Listed"
              value={
                team.appearances > 1
                  ? `${team.appearances} published teams use this six`
                  : "1 published team"
              }
            />
          )}
          {team.source_url && (
            <a
              href={team.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-accent-400 hover:underline"
            >
              original <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>

        {/* The rental code puts the actual team in your hands, so it gets the
            most prominent treatment on the sheet and is one click to copy. */}
        {typeof team.extra?.rental_code === "string" && (
          <div className="mt-3 flex items-center gap-3 rounded-lg border border-match-500/40 bg-match-500/5 px-3 py-2">
            <span className="text-[10px] uppercase tracking-wide text-match-400">
              Rental code
            </span>
            <button
              type="button"
              onClick={() => navigator.clipboard?.writeText(String(team.extra.rental_code))}
              title="Copy to clipboard"
              className="font-mono text-lg font-bold tracking-[0.15em] text-match-400 hover:text-match-500"
            >
              {String(team.extra.rental_code)}
            </button>
          </div>
        )}

        {team.spread_reference && (
          <p className="mt-3 rounded-lg border border-base-700 bg-base-900/60 px-3 py-2 text-xs text-base-300">
            This source publishes no stat spreads. The spreads below come from an
            identically-built list on{" "}
            <span className="text-base-100">{team.spread_reference.source.name}</span>
            {team.spread_reference.player_name && ` (${team.spread_reference.player_name})`} —
            same six, same items, abilities, alignments and moves.{" "}
            <Link
              to={`/team/${team.spread_reference.team_id}`}
              className="text-accent-400 hover:underline"
            >
              View that list
            </Link>
            . Treat them as that team's spreads, not this one's.
          </p>
        )}

        {/* 89% of the corpus comes from a source that publishes no stat
            points. Saying so beats silently omitting the section, which reads
            as the page being broken rather than the data being absent. */}
        {!team.spread_reference &&
          !team.members.some((m) => m.build?.stat_points) && (
            <p className="mt-3 rounded-lg border border-base-700 bg-base-900/60 px-3 py-2 text-xs text-base-300">
              <span className="text-base-100">{team.source.name}</span> publishes
              species, items, abilities, natures and moves, but not stat spreads —
              so this sheet has none. Teams from VGCPastes include them, and a team
              built identically to one of those borrows its spread with attribution.
            </p>
          )}

        {team.source.is_sample && (
          <p className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs text-amber-200/90">
            Synthetic development data. Species, items, moves and spreads are legal
            for this format, but the team itself was generated — it is not a real
            published team.
          </p>
        )}
      </header>

      <div className="mt-4 grid gap-2.5 md:grid-cols-2">
        {team.members.map((m) => (
          <BuildCard key={m.slot} member={m} />
        ))}
      </div>

      <p className="mt-6 font-mono text-[10px] text-base-400">
        species {team.species_fingerprint.slice(0, 16)} · build{" "}
        {team.build_fingerprint.slice(0, 16)}
      </p>
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <span>
      <span className="text-base-400">{label}:</span>{" "}
      <span className="text-base-200">{value}</span>
    </span>
  );
}

function BuildCard({ member }: { member: TeamMember }) {
  const b = member.build;
  const sp = b?.stat_points ?? {};
  const total = Object.values(sp).reduce((a, c) => a + c, 0);

  return (
    <section className="rounded-xl border border-base-800 bg-base-900/60 p-3">
      <div className="flex items-start gap-3">
        <PokemonSprite pokemon={member.pokemon} size="xl" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h2 className="truncate font-semibold">{member.pokemon.display_name}</h2>
            {member.pokemon.is_mega && (
              <span className="rounded bg-mega-500/20 px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase text-mega-400">
                Mega
              </span>
            )}
          </div>

          <dl className="mt-1 space-y-0.5 text-xs">
            <Row label="Item" value={b?.item?.name} highlight={b?.item?.is_mega_stone} />
            <Row label="Ability" value={b?.ability} />
            {/* Champions calls Natures "Stat Alignment". */}
            <Row label="Alignment" value={b?.stat_alignment} />
          </dl>
        </div>
      </div>

      {b && Object.keys(sp).length > 0 && (
        <div className="mt-3">
          <div className="mb-1 flex items-baseline justify-between">
            <span className="text-[10px] uppercase tracking-wide text-base-400">
              {/* Borrowed spreads are labelled at the point of reading, not
                  only in the banner above — a card read on its own must not
                  imply this player published these numbers. */}
              {b.stat_points_from_reference ? "Stat Points (matched list)" : "Stat Points"}
            </span>
            <span
              className={cn(
                "font-mono text-[10px] tabular-nums",
                total > SP_TOTAL_MAX ? "text-accent-400" : "text-base-400",
              )}
            >
              {total}/{SP_TOTAL_MAX}
            </span>
          </div>
          <div className="grid grid-cols-6 gap-1">
            {STAT_ORDER.map((k) => {
              const v = sp[k] ?? 0;
              return (
                <div key={k} className="text-center">
                  <div className="mb-0.5 h-8 rounded bg-base-800">
                    <div
                      className={cn(
                        "w-full rounded transition-none",
                        v === 0
                          ? "bg-transparent"
                          : b.stat_points_from_reference
                            ? "bg-base-500/70"
                            : "bg-accent-500/70",
                      )}
                      style={{
                        height: `${(v / SP_PER_STAT_MAX) * 100}%`,
                        marginTop: `${100 - (v / SP_PER_STAT_MAX) * 100}%`,
                      }}
                    />
                  </div>
                  <div className="font-mono text-[10px] tabular-nums text-base-300">{v}</div>
                  <div className="text-[9px] uppercase text-base-400">{STAT_LABELS[k]}</div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {b && b.moves.length > 0 && (
        <ul className="mt-3 grid grid-cols-2 gap-1">
          {b.moves.map((mv) => (
            <li
              key={mv.id}
              className="truncate rounded border border-base-800 bg-base-850 px-2 py-1 text-xs text-base-200"
            >
              {mv.name}
            </li>
          ))}
        </ul>
      )}

      {/* Data a source supplied that Champions has no concept of — shown rather
          than silently dropped. */}
      {b?.extra?.unmodelled_tera_type != null && (
        <p className="mt-2 font-mono text-[10px] text-base-400">
          source listed tera_type={String(b.extra.unmodelled_tera_type)} — not a
          Champions mechanic
        </p>
      )}
    </section>
  );
}

function Row({
  label,
  value,
  highlight,
}: {
  label: string;
  value?: string | null;
  highlight?: boolean;
}) {
  return (
    <div className="flex gap-2">
      <dt className="w-16 shrink-0 text-base-400">{label}</dt>
      <dd className={cn("truncate", highlight ? "text-mega-400" : "text-base-200")}>
        {value || "—"}
      </dd>
    </div>
  );
}
