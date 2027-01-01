"use client";

import { useId, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";

export type Bar = { key: string; /** Under the axis; empty for most bars of a long row. */ tick: string; full: string; value: number };

/** The next 1, 2 or 5 times a power of ten: an axis that ends on a round number. */
function roundUp(value: number): number {
  const power = 10 ** Math.floor(Math.log10(Math.max(1, value)));
  return Math.max(4, [1, 2, 5, 10].map((n) => n * power).find((n) => n >= value) ?? value);
}

/** Columns for one measure. One hue, because there is nothing to tell apart. The line above
 *  the plot reads out one bar: under the pointer, under the finger, or with the arrow keys. */
export function Columns({ title, note, bars, say, table }: { title: string; note?: string; bars: Bar[]; say: (bar: Bar) => string; table: ReactNode }) {
  const id = useId();
  const [at, setAt] = useState<number | null>(null);
  const top = roundUp(Math.max(...bars.map((b) => b.value)));
  const most = bars.reduce((best, b, i) => (b.value > bars[best].value ? i : best), 0);
  const shown = bars[at ?? most];

  const point = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    setAt(Math.min(bars.length - 1, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * bars.length))));
  };
  const key = (e: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    setAt((now) => Math.min(bars.length - 1, Math.max(0, (now ?? most) + step)));
  };

  return (
    <figure className="rounded-lg bg-surface p-4">
      <figcaption>
        <h2 id={id} className="font-semibold">
          {title}
        </h2>
        {note && <p className="text-sm text-muted">{note}</p>}
      </figcaption>
      <p aria-live="polite" className="tnum pt-2 pb-1 text-sm">
        {say(shown)}
      </p>
      <div className="flex gap-2">
        <div aria-hidden className="tnum flex h-40 w-6 shrink-0 flex-col justify-between text-right text-xs text-muted">
          <span className="-translate-y-1/2">{top}</span>
          <span className="-translate-y-1/2">{top / 2}</span>
          <span className="-translate-y-1/2">0</span>
        </div>
        <div className="min-w-0 flex-1">
          <div
            role="group"
            tabIndex={0}
            aria-labelledby={id}
            onPointerMove={point}
            onPointerDown={point}
            onPointerLeave={(e) => e.pointerType === "mouse" && setAt(null)}
            onBlur={() => setAt(null)}
            onKeyDown={key}
            className="relative flex h-40 cursor-crosshair touch-pan-y items-end border-b border-control"
          >
            <span className="pointer-events-none absolute inset-x-0 top-0 border-t border-line" />
            <span className="pointer-events-none absolute inset-x-0 top-1/2 border-t border-line" />
            {bars.map((b, i) => (
              <span key={b.key} className="relative flex h-full min-w-0 flex-1 items-end justify-center px-px">
                <span
                  style={{ height: `${(b.value / top) * 100}%` }}
                  className={`w-full max-w-6 rounded-t-[4px] bg-leaf transition-opacity ${at !== null && at !== i ? "opacity-45" : ""}`}
                />
              </span>
            ))}
          </div>
          <div aria-hidden className="tnum flex h-6 pt-1 text-xs text-muted">
            {bars.map((b) => (
              <span key={b.key} className="relative min-w-0 flex-1">
                <span className="absolute left-1/2 -translate-x-1/2 whitespace-nowrap">{b.tick}</span>
              </span>
            ))}
          </div>
        </div>
      </div>
      {table}
    </figure>
  );
}

/** The same numbers to read, and for a screen reader. */
export function AsTable({ label, head, rows }: { label: string; head: [string, string]; rows: [string, number][] }) {
  return (
    <details className="pt-2 text-sm">
      <summary className="inline-flex min-h-11 cursor-pointer items-center font-semibold underline">{label}</summary>
      <table className="tnum w-full">
        <thead>
          <tr className="border-b border-line text-left">
            <th className="py-1">{head[0]}</th>
            <th className="py-1 text-right">{head[1]}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, value]) => (
            <tr key={name} className="border-b border-line">
              <td className="py-1">{name}</td>
              <td className="py-1 text-right">{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
