import type { ShotInfo } from "@/lib/docs";

// A real screenshot with numbered highlights drawn over it, and the same numbers explained below,
// so the highlights work without relying on colour and are read out by screen readers.
export function Shot({ shot, caption }: { shot: ShotInfo; caption?: string }) {
  return (
    <figure className="flex flex-col gap-3">
      <div className="relative overflow-hidden rounded-xl border border-line bg-surface shadow-sm">
        {/* eslint-disable-next-line @next/next/no-img-element -- static screenshots, sized by their own pixels */}
        <img src={shot.src} alt={shot.alt} width={shot.width} height={shot.height} loading="lazy" decoding="async"
          className="block h-auto w-full" />
        {shot.marks.map((m, i) => {
          const [left, top, width, height] = m.box;
          return (
            <span key={i} aria-hidden className="pointer-events-none absolute rounded-md ring-2 ring-[var(--accent)] ring-offset-0 shadow-[0_0_0_9999px_transparent]"
              style={{ left: `${Math.max(0, left)}%`, top: `${Math.max(0, top)}%`, width: `${Math.min(width, 100 - Math.max(0, left))}%`, height: `${Math.min(height, 100 - Math.max(0, top))}%` }}>
              <span className="absolute -left-2.5 -top-2.5 flex h-5 w-5 items-center justify-center rounded-full bg-accent text-[11px] font-semibold text-white shadow tabular-nums">
                {i + 1}
              </span>
            </span>
          );
        })}
      </div>
      <figcaption className="flex flex-col gap-2 text-sm">
        {caption && <span className="text-muted">{caption}</span>}
        <ol className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
          {shot.marks.map((m, i) => (
            <li key={i} className="flex items-start gap-2">
              <span aria-hidden className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent text-[11px] font-semibold text-white tabular-nums">{i + 1}</span>
              <span>{m.label}</span>
            </li>
          ))}
        </ol>
      </figcaption>
    </figure>
  );
}
