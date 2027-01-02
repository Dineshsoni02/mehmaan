"use client";

import { copyText } from "@/lib/browser";
import Link from "next/link";
import { useEffect, useState } from "react";
import { z } from "zod";
import { Blank, Button, Field, inputClass, Notice, Sheet, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { DiningTable, TableVisit } from "@/lib/schemas";
import { rupees } from "@/lib/money";
import { errorText } from "@/lib/strings";
import { useBoard } from "../live-board";
import { useMe, useResource } from "../shell";

export default function TablesPage() {
  const { t } = useLang();
  const me = useMe();
  const owner = me.role === "owner";
  const tables = useResource((signal) =>
    api("/api/staff/tables", { schema: z.array(DiningTable), signal }),
  );
  const visits = useResource((signal) =>
    api("/api/staff/visits", { schema: z.array(TableVisit), signal }),
  );
  // Every change in the restaurant moves the cursor, so the list follows the board.
  const { cursor } = useBoard();
  const { reload } = visits;
  useEffect(() => reload(), [cursor, reload]);
  // A scan alone is not an event: nobody has to react to it.
  useEffect(() => {
    const timer = setInterval(reload, 20_000);
    return () => clearInterval(timer);
  }, [reload]);
  const toast = useToast();
  const [clearing, setClearing] = useState<DiningTable | null>(null);
  const [busy, setBusy] = useState(false);
  const [code, setCode] = useState<string | null>(null);
  const [form, setForm] = useState<DiningTable | "new" | null>(null);

  async function clear(table: DiningTable) {
    setBusy(true);
    try {
      await api(`/api/staff/tables/${table.id}/clear`, { method: "POST" });
      setClearing(null);
    } catch (error) {
      toast(errorText(t, error), "alert");
    }
    visits.reload();
    setBusy(false);
  }

  const replace = (table: DiningTable) =>
    tables.setData((all) =>
      all && (all.some((x) => x.id === table.id) ? all.map((x) => (x.id === table.id ? table : x)) : [...all, table]),
    );

  if (!tables.data) {
    return tables.error ? (
      <Blank icon="offline" text={errorText(t, tables.error)} action={<Button onClick={tables.reload}>{t.retry}</Button>} />
    ) : (
      <p role="status" className="p-6">
        {t.loading}
      </p>
    );
  }
  const shown = tables.data.find((x) => x.id === code) ?? null;
  return (
    <main className="mx-auto max-w-5xl px-4 py-4">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="display text-xl">{t.tables}</h1>
        <div className="flex gap-2">
          <Link
            href="/staff/codes"
            className="optical inline-flex min-h-11 items-center rounded-md border border-control bg-surface px-4 text-sm font-semibold"
          >
            {t.printCodes}
          </Link>
          {owner && (
            <Button look="primary" onClick={() => setForm("new")}>
              {t.addTable}
            </Button>
          )}
        </div>
      </div>
      <ul className="grid grid-cols-1 gap-3 min-[420px]:grid-cols-2 lg:grid-cols-3">
        {tables.data.map((table) => {
          const visit = visits.data?.find((v) => v.table_id === table.id);
          return (
            <li
              key={table.id}
              className={`flex flex-col gap-3 rounded-lg border-2 p-4 ${!table.active ? "border-dashed border-control" : visit ? "border-leaf bg-surface" : "border-transparent bg-surface"}`}
            >
              <div>
                <h2 className="display text-xl">{t.table(table.label)}</h2>
                <p className="text-sm text-muted">
                  {table.active ? t.seatsN(table.seats) : t.tableOff}
                  {table.active && visits.data && !visit && `, ${t.free}`}
                </p>
                {visit && (
                  <p className="pt-1 font-semibold">
                    {t.inUse(visit.rounds)}
                    {visit.rounds > 0 && <span className="tnum">, {rupees(visit.total_paise)}</span>}
                  </p>
                )}
              </div>
              <div className="mt-auto flex flex-wrap gap-2">
                {visit && (
                  <Button
                    look="primary"
                    className="basis-full"
                    aria-label={`${t.clearTable}: ${table.label}`}
                    disabled={visit.unfinished > 0}
                    title={visit.unfinished > 0 ? t.errors.table_busy : undefined}
                    onClick={() => setClearing(table)}
                  >
                    {t.clearTable}
                  </Button>
                )}
                <Button className="flex-1" aria-label={`${t.showCode}: ${table.label}`} onClick={() => setCode(table.id)}>
                  {t.showCode}
                </Button>
                {owner && (
                  <Button className="flex-1" aria-label={`${t.editTable}: ${table.label}`} onClick={() => setForm(table)}>
                    {t.editTable}
                  </Button>
                )}
              </div>
            </li>
          );
        })}
      </ul>

      <Sheet
        open={clearing !== null}
        onClose={() => setClearing(null)}
        title={clearing ? `${t.clearTable}: ${clearing.label}` : ""}
      >
        {clearing && (
          <div className="flex flex-col gap-4">
            <p>{t.clearSure}</p>
            <div className="flex flex-wrap gap-2">
              <Button look="primary" busy={busy} onClick={() => clear(clearing)}>
                {t.clearTable}
              </Button>
              <Button onClick={() => setClearing(null)}>{t.cancel}</Button>
            </div>
          </div>
        )}
      </Sheet>
      <Sheet open={shown !== null} onClose={() => setCode(null)} title={shown ? t.codeFor(shown.label) : ""}>
        {shown && <CodePanel key={shown.id} table={shown} onChange={replace} />}
      </Sheet>
      <Sheet open={form !== null} onClose={() => setForm(null)} title={form === "new" ? t.addTable : t.editTable}>
        {form !== null && (
          <TableForm
            table={form === "new" ? null : form}
            onSaved={(table) => {
              replace(table);
              setForm(null);
            }}
          />
        )}
      </Sheet>
    </main>
  );
}

function CodePanel({ table, onChange }: { table: DiningTable; onChange: (table: DiningTable) => void }) {
  const { t } = useLang();
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  async function rotate() {
    setBusy(true);
    try {
      onChange(await api(`/api/staff/tables/${table.id}/rotate`, { method: "POST", schema: DiningTable }));
      setAsking(false);
    } catch (error) {
      toast(errorText(t, error), "alert");
    }
    setBusy(false);
  }

  return (
    <div className="flex flex-col gap-4">
      {/* The version in the address makes the browser fetch the picture again after a change. */}
      {/* eslint-disable-next-line @next/next/no-img-element -- a signed-in SVG, nothing to optimise */}
      <img
        src={`/api/staff/tables/${table.id}/qr.svg?v=${table.code_version}`}
        alt={t.codeFor(table.label)}
        width={280}
        height={280}
        className="mx-auto rounded-md bg-white"
      />
      <div className="grid grid-cols-2 gap-2">
        <Button
          onClick={async () => {
            await copyText(table.link);
            toast(t.copied);
          }}
        >
          {t.copyLink}
        </Button>
        <a
          href={table.link}
          target="_blank"
          rel="noreferrer"
          className="optical inline-flex min-h-11 items-center justify-center rounded-md border border-control px-3 text-center text-sm font-semibold"
        >
          {t.openLink}
        </a>
      </div>
      {asking ? (
        <Notice tone="alert">
          <p>{t.newCodeWarning}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button look="danger" busy={busy} onClick={rotate}>
              {t.newCodeConfirm}
            </Button>
            <Button onClick={() => setAsking(false)}>{t.cancel}</Button>
          </div>
        </Notice>
      ) : (
        <Button onClick={() => setAsking(true)}>{t.newCode}</Button>
      )}
    </div>
  );
}

function TableForm({ table, onSaved }: { table: DiningTable | null; onSaved: (table: DiningTable) => void }) {
  const { t } = useLang();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setBusy(true);
        setError(null);
        const body = { label: form.get("label"), seats: Number(form.get("seats")) };
        try {
          onSaved(
            await api(table ? `/api/staff/tables/${table.id}` : "/api/staff/tables", {
              method: table ? "PUT" : "POST",
              body: table ? { ...body, active: form.get("active") === "on" } : body,
              schema: DiningTable,
            }),
          );
        } catch (e) {
          setError(e);
          setBusy(false);
        }
      }}
    >
      <Field label={t.tableName}>
        {(p) => <input {...p} name="label" required maxLength={20} defaultValue={table?.label} className={inputClass} />}
      </Field>
      <Field label={t.seats}>
        {(p) => <input {...p} name="seats" type="number" min={1} max={50} required defaultValue={table?.seats ?? 4} className={inputClass} />}
      </Field>
      {table && (
        <label className="flex min-h-11 items-center gap-3">
          <input type="checkbox" name="active" defaultChecked={table.active} className="size-5 accent-leaf" />
          {t.useTable}
        </label>
      )}
      {error !== null && <Notice tone="alert">{errorText(t, error)}</Notice>}
      <Button type="submit" look="primary" busy={busy}>
        {t.save}
      </Button>
    </form>
  );
}
