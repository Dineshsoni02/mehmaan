"use client";

import { z } from "zod";
import { Blank, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { en, hi, errorText } from "@/lib/strings";
import { useLang } from "@/lib/i18n";
import { DiningTable, Me } from "@/lib/schemas";
import { useResource } from "../(app)/shell";

/** A sheet of table cards to print. Always black on white, both languages on each card. */
export default function CodesPage() {
  const { t } = useLang();
  const data = useResource(async (signal) => {
    const [me, tables] = await Promise.all([
      api("/api/staff/me", { schema: Me, signal }),
      api("/api/staff/tables", { schema: z.array(DiningTable), signal }),
    ]);
    return { me, tables: tables.filter((x) => x.active) };
  });
  if (!data.data) {
    return data.error ? (
      <Blank icon="offline" text={errorText(t, data.error)} action={<Button onClick={data.reload}>{t.retry}</Button>} />
    ) : (
      <p role="status" className="p-6">
        {t.loading}
      </p>
    );
  }
  const { me, tables } = data.data;
  return (
    <main className="mx-auto max-w-4xl p-4 print:max-w-none print:p-0">
      <div className="mb-4 flex items-center justify-between gap-4 print:hidden">
        <div>
          <h1 className="display text-xl">{t.printCodes}</h1>
          <p className="text-sm text-muted">{t.printHint}</p>
        </div>
        <Button look="primary" onClick={() => window.print()}>
          {t.print}
        </Button>
      </div>
      <ul className="grid grid-cols-1 bg-white text-[#14231a] min-[420px]:grid-cols-2 print:grid-cols-2">
        {tables.map((table) => (
          <li key={table.id} className="flex break-inside-avoid flex-col items-center gap-1 border border-dashed border-[#7b8f7e] p-5 text-center">
            <p className="text-sm font-semibold">{me.restaurant_en}</p>
            <p className="display text-2xl">
              {en.table(table.label)}
            </p>
            <p lang="hi" className="display text-lg">
              {hi.table(table.label)}
            </p>
            {/* eslint-disable-next-line @next/next/no-img-element -- a signed-in SVG */}
            <img src={`/api/staff/tables/${table.id}/qr.svg?v=${table.code_version}`} alt={en.codeFor(table.label)} width={200} height={200} />
            <p className="text-sm">{en.scanToOrder}</p>
            <p lang="hi" className="text-sm">
              {hi.scanToOrder}
            </p>
          </li>
        ))}
      </ul>
    </main>
  );
}
