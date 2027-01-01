"use client";

import { useEffect, useState, type ReactNode } from "react";
import { AsTable, Columns } from "@/components/bars";
import { Blank } from "@/components/ui";
import { api } from "@/lib/api";
import { dayLabel } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { Report } from "@/lib/schemas";
import { Choices, Waiting } from "../page-parts";

const PERIODS = [7, 30, 90] as const;

export default function ReportsPage() {
  const { t, lang, name } = useLang();
  const [days, setDays] = useState<number>(7);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [turn, setTurn] = useState(0);

  useEffect(() => {
    const stop = new AbortController();
    api(`/api/staff/reports?days=${days}`, { schema: Report, signal: stop.signal })
      .then((r) => {
        setReport(r);
        setError(null);
      })
      .catch((e) => !stop.signal.aborted && setError(e));
    return () => stop.abort();
  }, [days, turn]);

  if (!report) return <Waiting error={error} retry={() => setTurn((n) => n + 1)} />;
  const r = report;
  const short = new Intl.DateTimeFormat(lang === "hi" ? "hi-IN-u-nu-latn" : "en-IN", { timeZone: "UTC", day: "numeric", month: "short" });
  const every = Math.ceil(r.days.length / 7);
  const hour = (h: number) => `${String(h).padStart(2, "0")}:00`;
  const notServed = r.rejected + r.timed_out + r.cancelled_by_staff;
  const handed = r.handoffs.person + r.handoffs.complaint + r.handoffs.refund;
  const most = r.top[0]?.quantity ?? 1;

  return (
    <main className="mx-auto flex max-w-4xl flex-col gap-4 px-4 py-4">
      <h1 className="display text-xl">{t.reports}</h1>
      <Choices label={t.period} value={days} onChange={setDays} options={PERIODS.map((n) => ({ value: n, label: t.lastDays(n) }))} />
      {r.orders === 0 && r.chats === 0 ? (
        <Blank icon="chart" text={t.reportEmpty} />
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label={t.ordersSent} value={r.orders} />
            <Tile
              label={t.timeToAccept}
              value={r.accept_median_s === null ? "–" : t.seconds(r.accept_median_s)}
              note={r.accept_p90_s !== null && t.timeToAcceptNote(t.seconds(r.accept_p90_s))}
            />
            <Tile label={t.turnedDown} value={notServed} note={t.turnedDownNote(r.rejected, r.timed_out, r.cancelled_by_staff)} />
            <Tile label={t.handoffs} value={handed} note={t.handoffsNote(r.handoffs.person, r.handoffs.complaint, r.handoffs.refund)} />
          </dl>
          {r.orders > 0 && (
            <>
              <Columns
                title={t.ordersPerDay}
                bars={r.days.map((d, i) => ({
                  key: d.day,
                  tick: (r.days.length - 1 - i) % every === 0 ? short.format(new Date(`${d.day}T00:00:00Z`)) : "",
                  full: dayLabel(d.day, lang),
                  value: d.orders,
                }))}
                say={(b) => `${b.full}: ${t.ordersN(b.value)}`}
                table={<AsTable label={t.asTable} head={[t.day, t.orderTable]} rows={r.days.map((d) => [dayLabel(d.day, lang), d.orders])} />}
              />
              <Columns
                title={t.busyHours}
                note={t.busyHoursNote}
                bars={r.hours.map((n, h) => ({ key: String(h), tick: h % 6 === 0 ? hour(h) : "", full: `${hour(h)}–${hour((h + 1) % 24)}`, value: n }))}
                say={(b) => `${b.full}: ${t.ordersN(b.value)}`}
                table={<AsTable label={t.asTable} head={[t.hour, t.orderTable]} rows={r.hours.map((n, h) => [hour(h), n])} />}
              />
              <section aria-labelledby="top" className="rounded-lg bg-surface p-4">
                <h2 id="top" className="pb-3 font-semibold">
                  {t.topDishes}
                </h2>
                <ol className="flex flex-col gap-3">
                  {r.top.map((item) => (
                    <li key={item.name_en}>
                      <p className="flex justify-between gap-3 text-sm">
                        {name(item)} <span className="tnum shrink-0 text-muted">{t.portionsN(item.quantity)}</span>
                      </p>
                      <span aria-hidden className="block h-3 rounded-r-[4px] bg-leaf" style={{ width: `${(item.quantity / most) * 100}%` }} />
                    </li>
                  ))}
                </ol>
              </section>
            </>
          )}
          <section aria-labelledby="assistant" className="flex flex-col gap-3">
            <h2 id="assistant" className="display text-lg">
              {t.assistant}
            </h2>
            <dl className="grid grid-cols-2 gap-3 md:grid-cols-3">
              <Tile label={t.withAssistant} value={t.ofOrders(r.orders_with_assistant, r.orders)} />
              <Tile label={t.chatsDone} value={t.ofOrders(r.chats_completed, r.chats)} note={t.chatsDoneNote} />
              <Tile label={t.assistantCost} value={`$${(r.ai_cost_nano_usd / 1e9).toFixed(2)}`} />
            </dl>
            <p className="text-sm text-muted">{t.reportChatNote(r.chat_days)}</p>
          </section>
        </>
      )}
    </main>
  );
}

function Tile({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 rounded-lg bg-surface p-4">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="display text-xl">{value}</dd>
      {note && <dd className="text-xs text-muted">{note}</dd>}
    </div>
  );
}
