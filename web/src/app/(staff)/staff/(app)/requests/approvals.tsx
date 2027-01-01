"use client";

import { useState } from "react";
import { Icon } from "@/components/icons";
import { Button, Notice, useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { rupees } from "@/lib/money";
import type { Approval } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

/** One question that only a person may answer. What is shown here is exactly what happens. */
export function ApprovalCard({ approval, now, onChanged }: { approval: Approval; now: number; onChanged: () => void }) {
  const { t, name } = useLang();
  const toast = useToast();
  const [busy, setBusy] = useState<"yes" | "no" | null>(null);
  const left = now ? Math.max(0, Date.parse(approval.expires_at) - now) : 0;
  const cancel = approval.action === "cancel_accepted_order";
  const title = cancel ? t.approvalCancel : t.approvalGift;

  async function decide(approve: boolean) {
    setBusy(approve ? "yes" : "no");
    try {
      await api(`/api/staff/approvals/${approval.id}/decide`, { body: { approve, args_hash: approval.args_hash } });
      toast(approve ? t.approvalSaidYes : t.approvalSaidNo);
    } catch (e) {
      const status = e instanceof ApiError && e.code === "already_decided" ? String(e.body.now) : null;
      toast(status ? (t.approvalEnded[status] ?? errorText(t, e)) : errorText(t, e), "alert");
    }
    onChanged();
    setBusy(null);
  }

  return (
    <li className="flex flex-col gap-3 rounded-lg bg-surface p-4">
      <div>
        <div className="flex items-baseline justify-between gap-3">
          <h2 className="display text-xl">{t.table(approval.table)}</h2>
          {now > 0 && (
            <span className={`tnum text-sm ${left < 120_000 ? "font-bold text-chilli" : "text-muted"}`}>
              {left > 0 ? t.timeLeft(t.minutes(Math.ceil(left / 60_000))) : t.timeUp}
            </span>
          )}
        </div>
        <p className="font-semibold">{title}</p>
        {approval.reason && (
          <p className="pt-1 text-sm break-words">
            <span className="text-muted">{t.guestWrote}:</span> {approval.reason}
          </p>
        )}
      </div>

      {approval.order && (
        <div className="rounded-md border border-line p-3">
          <p className="flex justify-between gap-3 pb-1 text-sm font-semibold">
            <span>
              {t.roundN(approval.order.round)}, {t.steps[approval.order.state as keyof typeof t.steps]}
            </span>
            <span className="tnum">{rupees(approval.order.totals.total_paise)}</span>
          </p>
          <ul className="text-sm">
            {approval.order.lines.map((line, i) => (
              <li key={i}>
                <span className="tnum font-semibold">{line.quantity}×</span> {name(line)}
                {line.options.length > 0 && <span className="text-muted"> ({line.options.map(name).join(", ")})</span>}
              </li>
            ))}
          </ul>
          {approval.order.state === "preparing" && <p className="pt-2 text-sm text-chilli">{t.approvalCooking}</p>}
        </div>
      )}
      {approval.dish_en && approval.price_paise !== null && (
        <p className="flex justify-between gap-3 rounded-md border border-line p-3 font-semibold">
          <span>{name({ name_en: approval.dish_en, name_hi: approval.dish_hi ?? approval.dish_en })}</span>
          <span className="tnum text-right text-sm font-normal text-muted">{t.approvalWorth(rupees(approval.price_paise))}</span>
        </p>
      )}
      {approval.chat.length > 0 && (
        <details className="rounded-md border border-line px-3">
          <summary className="optical min-h-11 cursor-pointer content-center text-sm font-semibold">{t.approvalChat}</summary>
          <ul className="flex flex-col gap-2 pb-3 text-sm">
            {approval.chat.map((line, i) => (
              <li key={i} className="break-words">
                <span className="text-muted">{line.who === "guest" ? t.guest : t.assistant}:</span> {line.text}
              </li>
            ))}
          </ul>
        </details>
      )}
      {!cancel && <Notice>{t.approvalNoMoney}</Notice>}
      <div className="grid grid-cols-2 gap-2">
        <Button
          look="primary"
          big
          busy={busy === "yes"}
          disabled={busy !== null}
          aria-label={`${cancel ? t.approveCancel : t.approveGift}: ${t.table(approval.table)}`}
          onClick={() => decide(true)}
        >
          <Icon name="check" size={20} /> {cancel ? t.approveCancel : t.approveGift}
        </Button>
        <Button
          big
          busy={busy === "no"}
          disabled={busy !== null}
          aria-label={`${cancel ? t.refuseCancel : t.refuseGift}: ${t.table(approval.table)}`}
          onClick={() => decide(false)}
        >
          {cancel ? t.refuseCancel : t.refuseGift}
        </Button>
      </div>
    </li>
  );
}
