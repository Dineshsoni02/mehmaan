"use client";

import type { ReactNode } from "react";
import { Blank, Button } from "@/components/ui";
import { useLang } from "@/lib/i18n";
import { errorText } from "@/lib/strings";

/** What a page shows until its data is there. */
export function Waiting({ error, retry }: { error: unknown; retry: () => void }) {
  const { t } = useLang();
  return error ? (
    <Blank icon="offline" text={errorText(t, error)} action={<Button onClick={retry}>{t.retry}</Button>} />
  ) : (
    <p role="status" className="p-6">
      {t.loading}
    </p>
  );
}

/** One of a few choices that change what the page shows. */
export function Choices<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly { value: T; label: ReactNode }[];
  onChange: (value: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={`optical inline-flex min-h-11 items-center rounded-full border px-4 text-sm font-semibold ${o.value === value ? "border-leaf bg-leaf text-on-leaf" : "border-control bg-surface text-ink"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export const Tag = ({ strong = false, children }: { strong?: boolean; children: ReactNode }) => (
  <span className={`optical inline-block rounded-sm px-2 pb-0.5 text-xs font-semibold ${strong ? "bg-leaf text-on-leaf" : "bg-sunken"}`}>
    {children}
  </span>
);
