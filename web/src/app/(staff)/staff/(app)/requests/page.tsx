"use client";

import { useState } from "react";
import { Icon } from "@/components/icons";
import { Blank, Button, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import type { Ticket } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useBoard } from "../live-board";
import { ApprovalCard } from "./approvals";

export default function RequestsPage() {
  const { t } = useLang();
  const { orders, tickets, approvals, now, error, retry } = useBoard();
  if (!orders) {
    return error ? (
      <Blank icon="offline" text={errorText(t, error)} action={<Button onClick={retry}>{t.retry}</Button>} />
    ) : (
      <p role="status" className="p-6">
        {t.loading}
      </p>
    );
  }
  const open = tickets.filter((x) => !x.closed_at);
  const closed = tickets.filter((x) => x.closed_at);
  const asked = approvals.filter((x) => x.status === "pending");
  const answered = approvals.filter((x) => x.status !== "pending");
  return (
    <main className="mx-auto max-w-3xl px-4 py-4">
      <h1 className="display pb-4 text-xl">{t.requests}</h1>
      {open.length + asked.length === 0 && <Blank icon="check" text={t.requestNone} />}
      <ul className="flex flex-col gap-3">
        {asked.map((approval) => (
          <ApprovalCard key={approval.id} approval={approval} now={now} onChanged={retry} />
        ))}
        {open.map((ticket) => (
          <TicketCard key={ticket.id} ticket={ticket} now={now} onClosed={retry} />
        ))}
      </ul>
      {closed.length + answered.length > 0 && (
        <section aria-labelledby="dealt-with" className="pt-8">
          <h2 id="dealt-with" className="pb-2 font-semibold">
            {t.requestDealtWith}
          </h2>
          <ul className="divide-y divide-line text-sm text-muted">
            {answered.map((a) => (
              <li key={a.id} className="flex gap-3 py-2">
                <Icon name={a.status === "executed" ? "check" : "close"} size={18} className="shrink-0" />
                <span>
                  {t.table(a.table)}, {a.action === "give_item" ? t.approvalGift : t.approvalCancel}:{" "}
                  {t.approvalEnded[a.status]}
                  {a.outcome && ` ${t.approvalWhy[a.outcome] ?? ""}`}
                  {a.decided_by && ` (${a.decided_by})`}
                </span>
              </li>
            ))}
            {closed.map((ticket) => (
              <li key={ticket.id} className="flex gap-3 py-2">
                <Icon name="check" size={18} className="shrink-0" />
                <span>
                  {t.table(ticket.table)}, {t.requestKind[ticket.kind]}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}

function TicketCard({ ticket, now, onClosed }: { ticket: Ticket; now: number; onClosed: () => void }) {
  const { t } = useLang();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const minutes = now ? Math.max(0, Math.floor((now - Date.parse(ticket.created_at)) / 60_000)) : 0;

  async function close() {
    setBusy(true);
    try {
      await api(`/api/staff/tickets/${ticket.id}/close`, { method: "POST" });
      onClosed();
    } catch (e) {
      toast(errorText(t, e), "alert");
      setBusy(false);
    }
  }

  return (
    <li className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-lg bg-surface p-4">
      <div className="min-w-0 flex-1 basis-56">
        <div className="flex items-baseline justify-between gap-3">
          <h2 className="display text-xl">{t.table(ticket.table)}</h2>
          <span className={`tnum text-sm ${minutes >= 5 ? "font-bold text-chilli" : "text-muted"}`}>{t.minutes(minutes)}</span>
        </div>
        <p className="font-semibold">{t.requestKind[ticket.kind]}</p>
        {ticket.message && (
          <p className="pt-1 text-sm break-words">
            <span className="text-muted">{t.guestWrote}:</span> {ticket.message}
          </p>
        )}
        {ticket.kind === "refund" && <p className="pt-1 text-sm text-muted">{t.noMoneyMoves}</p>}
      </div>
      <Button
        look="primary"
        big
        busy={busy}
        className="grow sm:grow-0"
        aria-label={`${t.requestDone}: ${t.table(ticket.table)}`}
        onClick={close}
      >
        <Icon name="check" size={20} /> {t.requestDone}
      </Button>
    </li>
  );
}
