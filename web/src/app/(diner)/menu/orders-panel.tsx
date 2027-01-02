"use client";

import * as m from "motion/react-m";
import { useState } from "react";
import { Icon, type IconName } from "@/components/icons";
import { Button, Notice, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { rupees } from "@/lib/money";
import type { DinerOrder } from "@/lib/schemas";
import { errorText, type Strings } from "@/lib/strings";
import { useNow } from "@/lib/use-live";
import type { LiveOrders } from "./diner-app";

const STEPS: [keyof Strings["steps"], IconName][] = [
  ["awaiting_staff", "orders"],
  ["accepted", "check"],
  ["preparing", "pan"],
  ["ready", "bell"],
  ["served", "tray"],
];

/** Closed by someone other than the diner, so they have to be told. */
export const isProblem = (o: DinerOrder) =>
  o.state === "rejected" || (o.state === "cancelled" && o.close_reason !== "diner_cancelled");

export function statusText(t: Strings, o: DinerOrder): string {
  if (o.state === "rejected" || o.state === "cancelled") {
    return t.closed[o.close_reason ?? "other"] ?? t.closed.other;
  }
  return t.stateNow[o.state];
}

export function OrdersPanel({ data, lost, onChanged }: { data: LiveOrders; lost: boolean; onChanged: () => void }) {
  const { t } = useLang();
  return (
    <div className="flex flex-col gap-4">
      {lost && <Notice tone="alert">{t.reconnecting}</Notice>}
      {data.orders.map((order) => (
        <OrderCard key={order.id} order={order} skew={data.skew} onChanged={onChanged} />
      ))}
      <p className="flex items-baseline justify-between border-t border-line pt-3">
        <span className="font-semibold">{t.tableTotal}</span>
        <span className="display tnum text-xl">{rupees(data.table_total_paise)}</span>
      </p>
    </div>
  );
}

function OrderCard({ order, skew, onChanged }: { order: DinerOrder; skew: number; onChanged: () => void }) {
  const { t, name } = useLang();
  const toast = useToast();
  const now = useNow();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const at = STEPS.findIndex(([state]) => state === order.state);
  const waiting = order.state === "awaiting_staff";
  const asked = order.cancel_request?.status;
  const deciding = asked === "pending" || asked === "approved";
  const inKitchen = order.state === "accepted" || order.state === "preparing";
  const canCancel = order.mine && !order.gift && !deciding && (waiting || inKitchen);
  const overdue = waiting && now > 0 && now + skew > Date.parse(order.expires_at);

  async function cancel() {
    setBusy(true);
    try {
      await api(`/api/diner/orders/${order.id}/cancel`, { method: "POST" });
    } catch (error) {
      toast(errorText(t, error), "alert");
    }
    onChanged();
    setBusy(false);
    setAsking(false);
  }

  return (
    <article aria-label={t.orderN(order.round)} className="rounded-lg border border-line p-4">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="display text-lg">
          {t.orderN(order.round)}
          {order.gift && <span className="text-leaf">, {t.onTheHouse}</span>}
        </h3>
        <span className={`tnum font-semibold ${at < 0 ? "text-muted line-through" : ""}`}>
          {rupees(order.totals.total_paise)}
        </span>
      </div>

      {at >= 0 ? (
        <>
          <p className="pb-3 font-semibold">{statusText(t, order)}</p>
          <ol className="relative grid grid-cols-5">
            <span aria-hidden className="absolute top-5 right-[10%] left-[10%] h-1 -translate-y-1/2 rounded-full bg-sunken">
              <m.span
                className="block h-full origin-left rounded-full bg-leaf"
                initial={false}
                animate={{ scaleX: at / (STEPS.length - 1) }}
                transition={{ duration: 0.5, ease: [0.2, 0.8, 0.2, 1] }}
              />
            </span>
            {STEPS.map(([state, icon], i) => (
              <li
                key={state}
                aria-current={i === at ? "step" : undefined}
                className={`relative flex flex-col items-center gap-1 text-center text-xs ${i === at ? "font-bold" : "text-muted"}`}
              >
                <span
                  className={`grid size-10 place-items-center rounded-full transition-colors duration-500 ${i === at ? "bg-haldi text-on-haldi" : i < at ? "bg-leaf text-on-leaf" : "border border-line bg-surface"}`}
                >
                  <Icon name={icon} size={20} />
                </span>
                {t.steps[state]}
              </li>
            ))}
          </ol>
        </>
      ) : isProblem(order) ? (
        <div className="py-2">
          <Notice tone="alert">{statusText(t, order)}</Notice>
        </div>
      ) : (
        <p className="py-1 text-muted">{statusText(t, order)}</p>
      )}
      {overdue && (
        <div className="pt-3">
          <Notice tone="alert">{t.tooLong}</Notice>
        </div>
      )}

      <ul className="mt-3 border-t border-line pt-3 text-sm">
        {order.lines.map((line, i) => (
          <li key={i} className="flex gap-2">
            <span className="tnum w-7 shrink-0 font-semibold">{line.quantity}×</span>
            <span className="min-w-0 flex-1">
              {name(line)}
              {line.options.length > 0 && <span className="text-muted"> ({line.options.map(name).join(", ")})</span>}
            </span>
            <span className="tnum">{rupees(line.line_total_paise)}</span>
          </li>
        ))}
        {order.totals.discount_paise > 0 && order.offer_name_en && (
          <li className="flex gap-2 pt-1">
            <span className="w-7 shrink-0">
              <Icon name="tag" size={16} className="mt-0.5 text-leaf" />
            </span>
            <span className="min-w-0 flex-1">
              {name({ name_en: order.offer_name_en, name_hi: order.offer_name_hi ?? order.offer_name_en })}
            </span>
            <span className="tnum">{rupees(-order.totals.discount_paise)}</span>
          </li>
        )}
      </ul>

      {!order.mine && at >= 0 && at < 4 && <p className="pt-3 text-sm text-muted">{t.fromOtherPhone}</p>}
      {inKitchen && order.cancel_request && asked !== "executed" && (
        <div role="status" className="pt-3">
          <Notice tone={deciding ? "calm" : "alert"}>{t.cancelAsked[order.cancel_request.status]}</Notice>
        </div>
      )}
      {canCancel && !asking && (
        <Button className="mt-3 w-full" onClick={() => setAsking(true)}>
          {waiting ? t.cancelOrder : t.askToCancel}
        </Button>
      )}
      {canCancel && asking && (
        <div role="group" aria-label={t.cancelSure} className="mt-3">
          <p className="pb-2 font-semibold">{t.cancelSure}</p>
          {!waiting && <p className="pb-3 text-sm text-muted">{t.askToCancelNote}</p>}
          <div className="grid grid-cols-2 gap-2">
            <Button look="danger" busy={busy} onClick={cancel}>
              {waiting ? t.cancelOrder : t.askStaffNow}
            </Button>
            <Button onClick={() => setAsking(false)}>{t.keepOrder}</Button>
          </div>
        </div>
      )}
      {at === 3 && <p className="pt-3 text-sm text-muted">{t.toCancelAsk}</p>}
    </article>
  );
}
