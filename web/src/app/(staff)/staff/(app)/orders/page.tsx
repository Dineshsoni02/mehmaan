"use client";

import { AnimatePresence, LayoutGroup, useReducedMotion } from "motion/react";
import * as m from "motion/react-m";
import { useState, type ReactNode } from "react";
import { DietMark } from "@/components/dish-marks";
import { Icon, type IconName } from "@/components/icons";
import { Blank, Button, IconButton, Notice, Sheet } from "@/components/ui";
import { useLang } from "@/lib/i18n";
import { rupees } from "@/lib/money";
import type { Order, OrderState } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useBoard } from "../live-board";

type Closing = { order: Order; to: "rejected" | "cancelled" };

export default function OrdersPage() {
  const { t } = useLang();
  const { orders, error, retry, act } = useBoard();
  const [closing, setClosing] = useState<Closing | null>(null);
  const reduced = useReducedMotion();

  if (!orders) {
    return error ? (
      <Blank icon="offline" text={errorText(t, error)} action={<Button onClick={retry}>{t.retry}</Button>} />
    ) : (
      <p role="status" className="p-6">
        {t.loading}
      </p>
    );
  }
  const still = reduced ?? false;
  const pick = (...states: OrderState[]) => orders.filter((o) => states.includes(o.state));
  const done = pick("served", "rejected", "cancelled").sort((a, b) =>
    b.state_changed_at.localeCompare(a.state_changed_at),
  );
  const card = (order: Order) => (
    <OrderCard key={order.id} order={order} onClose={(to) => setClosing({ order, to })} />
  );

  return (
    <main className="px-4 py-4">
      <h1 className="sr-only">{t.board}</h1>
      <LayoutGroup>
        <div className="grid items-start gap-4 md:grid-cols-2 lg:grid-cols-3">
          <Column name="new" icon="bell" orders={pick("awaiting_staff")} wide card={card} />
          <Column name="kitchen" icon="pan" orders={pick("accepted", "preparing")} card={card} />
          <Column name="ready" icon="tray" orders={pick("ready")} card={card} />
        </div>
        <section aria-labelledby="done" className="mt-6 rounded-xl border border-line p-3">
          <h2 id="done" className="display flex items-center gap-2 px-1 pb-2 text-lg">
            <Icon name="check" /> {t.columns.done}
          </h2>
          {done.length === 0 && <p className="px-1 text-sm text-muted">{t.columnEmpty.done}</p>}
          <ul className="grid gap-x-6 md:grid-cols-2 lg:grid-cols-3">
            {done.map((o) => (
              <m.li key={o.id} layoutId={still ? undefined : o.id} layout={still ? false : "position"} className="flex items-baseline gap-3 border-b border-line px-1 py-2.5 text-sm">
                <span className="font-semibold">{t.table(o.table)}</span>
                <span className={`min-w-0 flex-1 ${o.close_reason === "timed_out" ? "font-semibold text-chilli" : "text-muted"}`}>
                  {o.state === "served" ? t.steps.served : (t.doneReason[o.close_reason ?? "other"] ?? t.doneReason.other)}
                </span>
                <span className="tnum">{rupees(o.totals.total_paise)}</span>
              </m.li>
            ))}
          </ul>
        </section>
      </LayoutGroup>

      <Sheet
        open={closing !== null}
        onClose={() => setClosing(null)}
        title={closing ? (closing.to === "rejected" ? t.rejectTitle : t.cancelTitle)(closing.order.table) : ""}
      >
        {closing && (
          <div className="flex flex-col gap-2">
            <p className="pb-1 text-muted">{t.tellDiner}</p>
            {Object.entries(closing.to === "rejected" ? t.rejectReasons : t.cancelReasons).map(([reason, label]) => (
              <Button
                key={reason}
                big
                className="justify-start text-left"
                onClick={() => {
                  setClosing(null);
                  void act(closing.order, closing.to, reason);
                }}
              >
                {label}
              </Button>
            ))}
          </div>
        )}
      </Sheet>
    </main>
  );
}

function Column({
  name,
  icon,
  orders,
  card,
  wide = false,
}: {
  name: "new" | "kitchen" | "ready";
  icon: IconName;
  orders: Order[];
  card: (order: Order) => ReactNode;
  wide?: boolean;
}) {
  const { t } = useLang();
  return (
    <section
      aria-labelledby={`column-${name}`}
      className={`rounded-xl bg-sunken p-3 lg:min-h-96 ${wide ? "md:col-span-2 lg:col-span-1" : ""}`}
    >
      <h2 id={`column-${name}`} className="display flex items-center gap-2 px-1 pb-3 text-lg">
        <Icon name={icon} /> <span className="optical">{t.columns[name]}</span>
        <span className="tnum optical ml-auto min-w-8 rounded-full bg-surface px-2 text-center text-base">{orders.length}</span>
      </h2>
      {orders.length === 0 && <p className="px-1 pb-2 text-sm text-muted">{t.columnEmpty[name]}</p>}
      <ul className={`grid items-start gap-3 ${wide ? "md:grid-cols-2 lg:grid-cols-1" : ""}`}>
        <AnimatePresence mode="popLayout" initial={false}>
          {orders.map(card)}
        </AnimatePresence>
      </ul>
    </section>
  );
}

const NEXT: Partial<Record<OrderState, { to: OrderState; label: "accept" | "startCooking" | "markReady" | "markServed" }>> = {
  awaiting_staff: { to: "accepted", label: "accept" },
  accepted: { to: "preparing", label: "startCooking" },
  preparing: { to: "ready", label: "markReady" },
  ready: { to: "served", label: "markServed" },
};

function OrderCard({ order, onClose }: { order: Order; onClose: (to: "rejected" | "cancelled") => void }) {
  const { t, name } = useLang();
  const { act, now } = useBoard();
  const [busy, setBusy] = useState(false);
  // MotionConfig stops transforms but not layout changes, so those are left out here.
  const still = useReducedMotion();
  const isNew = order.state === "awaiting_staff";
  const next = NEXT[order.state];
  const minutes = now ? Math.max(0, Math.floor((now - Date.parse(order.submitted_at)) / 60_000)) : 0;
  const left = now ? Math.floor((Date.parse(order.expires_at) - now) / 1000) : null;

  return (
    <m.li
      layoutId={still ? undefined : order.id}
      layout={still ? false : "position"}
      initial={{ opacity: 0, scale: still ? 1 : 0.96 }}
      animate={{ opacity: 1, scale: 1 }}
      exit={{ opacity: 0 }}
      transition={{ type: "spring", stiffness: 380, damping: 34 }}
      aria-label={`${t.table(order.table)}, ${t.roundN(order.round)}`}
      className={`relative rounded-lg border-2 bg-surface p-3 shadow-card ${isNew ? "border-chilli" : order.state === "preparing" ? "border-haldi" : "border-transparent"}`}
    >
      {isNew && (
        <span
          aria-hidden
          className="pointer-events-none absolute -inset-1.5 animate-[attention_1.2s_ease-in-out_infinite] rounded-xl border-4 border-chilli"
        />
      )}
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="display text-xl">{t.table(order.table)}</h3>
          <p className="tnum text-sm text-muted">
            #{order.number}, {t.roundN(order.round)}, {minutes ? t.minutes(minutes) : t.justNow}
          </p>
        </div>
        {!isNew && (
          <IconButton icon="close" label={t.cancelTitle(order.table)} onClick={() => onClose("cancelled")} />
        )}
      </div>

      {order.state === "preparing" && (
        <p className="mt-1 inline-flex items-center gap-1.5 rounded-sm bg-haldi-soft px-2 text-sm font-semibold">
          <Icon name="pan" size={18} /> <span className="optical">{t.steps.preparing}</span>
        </p>
      )}
      {isNew && left !== null && (
        <p className={`tnum mt-1 flex items-center gap-1.5 text-sm font-semibold ${left < 60 ? "text-chilli" : ""}`}>
          <Icon name="clock" size={18} />
          <span className="optical">
            {left > 0 ? t.timeLeft(`${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`) : t.timeUp}
          </span>
        </p>
      )}
      {order.flags.length > 0 && (
        <div className="mt-2">
          <Notice tone="alert">
            <strong>{order.flags.map((f) => t.flag[f] ?? f).join(", ")}.</strong> {t.flagNote}
          </Notice>
        </div>
      )}

      <ul className="my-3 flex flex-col gap-1.5">
        {order.lines.map((line, i) => (
          <li key={i} className="flex gap-2 leading-snug">
            <span className="display tnum w-8 shrink-0 text-lg leading-snug">{line.quantity}×</span>
            <span className="min-w-0 flex-1 font-semibold">
              {name(line)}
              {line.options.length > 0 && (
                <span className="block text-sm font-bold text-chilli">{line.options.map(name).join(", ")}</span>
              )}
            </span>
            <span className="pt-0.5">
              <DietMark diet={line.diet} />
            </span>
          </li>
        ))}
      </ul>
      <p className="tnum pb-3 text-sm text-muted">
        {t.itemsN(order.item_count)}, {rupees(order.totals.total_paise)}
      </p>

      {next && (
        <div className="flex gap-2">
          <Button
            look={isNew ? "primary" : "quiet"}
            big
            busy={busy}
            className="flex-1"
            aria-label={`${t[next.label]}: ${t.table(order.table)}`}
            onClick={async () => {
              setBusy(true);
              await act(order, next.to);
              setBusy(false);
            }}
          >
            {t[next.label]}
          </Button>
          {isNew && (
            <Button big aria-label={`${t.reject}: ${t.table(order.table)}`} onClick={() => onClose("rejected")}>
              {t.reject}
            </Button>
          )}
        </div>
      )}
    </m.li>
  );
}
