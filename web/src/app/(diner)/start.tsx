"use client";

import { useState } from "react";
import { LanguageButton, ThemeButton } from "@/components/ui";
import { useLang } from "@/lib/i18n";
import type { Demo } from "@/lib/schemas";

const link =
  "optical inline-flex min-h-14 items-center justify-center rounded-md px-5 text-center text-lg font-semibold transition-transform duration-150 active:scale-[0.97]";

/** Only in the local demo: both sides of the restaurant, one tap away. */
export function Start({ demo }: { demo: Demo }) {
  const { t, lang } = useLang();
  const [label, setLabel] = useState(demo.tables[0]?.label ?? "");
  const table = demo.tables.find((x) => x.label === label);
  return (
    <main className="mx-auto max-w-4xl px-5 py-6">
      <div className="flex items-center justify-between gap-4">
        <p className="display text-lg">{lang === "hi" ? demo.restaurant_hi : demo.restaurant_en}</p>
        <div className="flex">
          <LanguageButton />
          <ThemeButton cookie="mh_theme" />
        </div>
      </div>
      <h1 className="display mt-6 text-3xl text-leaf">{t.demoTitle}</h1>
      <p className="mt-2 max-w-prose text-muted">{t.demoNote}</p>

      <div className="mt-7 grid items-start gap-4 md:grid-cols-[3fr_2fr]">
        <section aria-labelledby="guest" className="rounded-lg bg-surface p-5">
          <h2 id="guest" className="display text-xl">
            {t.demoGuest}
          </h2>
          <p className="mt-1 text-muted">{t.demoGuestText}</p>
          <div className="mt-4 flex flex-col gap-6 sm:flex-row sm:items-start">
            <div className="flex min-w-0 flex-1 flex-col gap-4">
              <label className="flex flex-col gap-1.5 text-sm font-semibold">
                {t.demoPickTable}
                <select
                  value={label}
                  onChange={(event) => setLabel(event.target.value)}
                  className="min-h-11 rounded-sm border border-control bg-surface px-3 text-base text-ink"
                >
                  {demo.tables.map((x) => (
                    <option key={x.label} value={x.label}>
                      {t.table(x.label)}
                    </option>
                  ))}
                </select>
              </label>
              {table && (
                <a href={table.path} target="_blank" className={`${link} bg-leaf text-on-leaf`}>
                  {t.demoOpenMenu}
                </a>
              )}
              {demo.bookings && (
                <a href={`/book/${demo.slug}`} target="_blank" className="self-start py-3 text-sm font-semibold underline underline-offset-4">
                  {t.demoBook}
                </a>
              )}
            </div>
            {demo.phones && table && (
              <div className="w-44 self-center sm:self-start">
                {/* eslint-disable-next-line @next/next/no-img-element -- a drawing from the API */}
                <img
                  src={`/api/demo/qr.svg?table=${encodeURIComponent(label)}`}
                  alt={t.codeFor(label)}
                  width={176}
                  height={176}
                  className="rounded-md bg-white"
                />
                <p className="mt-2 text-sm font-semibold">{t.demoScan}</p>
                <p className="text-sm text-muted">{t.demoScanSame}</p>
              </div>
            )}
          </div>
          {!demo.phones && <p className="mt-4 text-sm text-muted">{t.demoNoPhones}</p>}
        </section>

        <section aria-labelledby="staff" className="rounded-lg bg-surface p-5">
          <h2 id="staff" className="display text-xl">
            {t.demoStaff}
          </h2>
          <p className="mt-1 text-muted">{t.demoStaffText}</p>
          <div className="mt-4 flex flex-col gap-3">
            {demo.accounts.map((a) => (
              <a key={a.role} href={`/staff/login?as=${a.role}`} target="_blank" className={`${link} border border-control`}>
                {t.demoAs[a.role]}
              </a>
            ))}
          </div>
        </section>
      </div>
      {!demo.assistant && <p className="mt-5 text-sm text-muted">{t.demoNoAssistant}</p>}
    </main>
  );
}
