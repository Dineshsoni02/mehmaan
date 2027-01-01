"use client";

import { useLang } from "@/lib/i18n";
import type { Item } from "@/lib/schemas";

/** The square-and-dot mark diners in India already read. Shape differs as well as
 *  colour, so it does not rely on telling red from green. */
export function DietMark({ diet }: { diet: Item["diet"] }) {
  const { t } = useLang();
  const green = diet === "veg" || diet === "vegan";
  const colour = green ? "text-[#1f7a35]" : diet === "egg" ? "text-[#a8650a]" : "text-[#9a3412]";
  return (
    <span role="img" aria-label={t.diet[diet]} title={t.diet[diet]} className={`inline-block shrink-0 ${colour}`}>
      <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
        <rect x="1" y="1" width="14" height="14" rx="2.5" fill="#fff" stroke="currentColor" strokeWidth="1.8" />
        {green ? <circle cx="8" cy="8" r="3.6" fill="currentColor" /> : <path d="M8 4l4.2 7.600H3.800z" fill="currentColor" />}
      </svg>
    </span>
  );
}

export function SpiceMark({ spice }: { spice: number }) {
  const { t } = useLang();
  if (spice < 1) return null;
  return (
    <span role="img" aria-label={t.spice[spice]} title={t.spice[spice]} className="inline-flex text-chilli">
      {Array.from({ length: spice }, (_, i) => (
        <svg key={i} viewBox="0 0 10 16" width="9" height="15" aria-hidden="true">
          <path d="M5.5 3.500C9 5 8.5 11 2 15 3.5 11 2 8 3 5.5 3.5 4.2 4.5 3.4 5.5 3.500z" fill="currentColor" />
          <path d="M5.4 3.800C5.3 2.5 6 1.5 7.2 1" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" fill="none" />
        </svg>
      ))}
    </span>
  );
}

export function Allergens({ item }: { item: Item }) {
  const { t } = useLang();
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">{t.allergens}</h3>
      {item.allergens === null ? (
        <p className="text-sm">{t.allergensUnknown}</p>
      ) : item.allergens.length === 0 ? (
        <p className="text-sm">{t.allergensNone}</p>
      ) : (
        <ul className="flex flex-wrap gap-1.5">
          {item.allergens.map((a) => (
            <li key={a} className="rounded-sm bg-sunken px-2.5 pt-1.5 pb-0.5 text-sm font-semibold">
              {t.allergenNames[a] ?? a}
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-muted">{t.allergenNotice}</p>
    </section>
  );
}
