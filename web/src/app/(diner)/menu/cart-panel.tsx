"use client";

import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { useState, useSyncExternalStore } from "react";
import { z } from "zod";
import { Amount } from "@/components/amount";
import { DishArt } from "@/components/dish-art";
import { Stepper } from "@/components/stepper";
import { Blank, Button, Notice } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { quantityOf, type CartStore } from "@/lib/cart-store";
import { useLang } from "@/lib/i18n";
import { rupees } from "@/lib/money";
import { errorText } from "@/lib/strings";

const Missing = z.array(z.object({ name_en: z.string(), name_hi: z.string(), left: z.int().nullable().optional() }));

export function CartPanel({
  store,
  onSent,
  onMenuChanged,
}: {
  store: CartStore;
  onSent: () => void;
  onMenuChanged: () => void;
}) {
  const { t, name } = useLang();
  const snapshot = useSyncExternalStore(store.subscribe, store.get, store.get);
  const { cart, wanted } = snapshot;
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const missing =
    error instanceof ApiError && error.code === "items_unavailable" ? (Missing.safeParse(error.body.items).data ?? []) : [];

  async function send() {
    setBusy(true);
    setError(null);
    try {
      await api("/api/diner/orders", {
        // The same cart always gives the same key, so a second try after a lost answer,
        // even after a reload, finds the order that was already made.
        key: `${cart.id}:${cart.version}`,
        body: { cart_id: cart.id, version: cart.version, expected_total_paise: cart.totals.total_paise },
      });
      await store.refresh().catch(() => {});
      onSent();
    } catch (e) {
      setError(e instanceof ApiError && e.status === 0 ? new ApiError(0, "send_failed") : e);
      await store.refresh().catch(() => {});
      if (e instanceof ApiError && e.status === 409) onMenuChanged();
    }
    setBusy(false);
  }

  if (cart.lines.length === 0) return <Blank icon="tray" text={t.cartEmpty} />;
  const gone = cart.lines.some((line) => !line.available);

  return (
    <div className="flex flex-col gap-4">
      <ul className="flex flex-col divide-y divide-line">
        <AnimatePresence initial={false}>
          {cart.lines.map((line) => {
            const quantity = quantityOf(snapshot, line.menu_item_id, line.option_ids);
            const set = (n: number) => store.setQuantity(line.menu_item_id, line.option_ids, n);
            return (
              <m.li
                key={[line.menu_item_id, ...line.option_ids].join()}
                layout="position"
                exit={{ opacity: 0, x: -24 }}
                transition={{ duration: 0.18 }}
                className="flex items-center gap-3 py-3"
              >
                <DishArt
                  art={line.art}
                  name={line.name_en}
                  className={`size-14 shrink-0 rounded-sm p-1 ${line.available ? "" : "opacity-60 grayscale"}`}
                />
                <div className="min-w-0 flex-1">
                  <p className="leading-tight font-semibold">{name(line)}</p>
                  {line.options.length > 0 && <p className="text-sm text-muted">{line.options.map(name).join(", ")}</p>}
                  {line.available ? (
                    <p className="tnum text-sm text-muted">{rupees(line.line_total_paise)}</p>
                  ) : (
                    <p className="text-sm font-semibold text-chilli">{t.ranOut}</p>
                  )}
                </div>
                {line.available ? (
                  <div className="w-32 shrink-0">
                    <Stepper name={name(line)} quantity={quantity} onChange={set} />
                  </div>
                ) : (
                  <Button aria-label={`${t.remove}: ${name(line)}`} onClick={() => set(0)}>
                    {t.remove}
                  </Button>
                )}
              </m.li>
            );
          })}
        </AnimatePresence>
      </ul>

      <dl className="tnum grid grid-cols-[1fr_auto] gap-y-1 text-sm">
        {(
          [
            [t.subtotal, cart.totals.subtotal_paise],
            [t.cgst, cart.totals.cgst_paise],
            [t.sgst, cart.totals.sgst_paise],
            [t.roundOff, cart.totals.round_off_paise],
          ] as const
        ).map(([label, paise]) => (
          <div key={label} className="contents text-muted">
            <dt>{label}</dt>
            <dd className="text-right">{rupees(paise)}</dd>
          </div>
        ))}
        <dt className="display pt-1 text-lg">{t.total}</dt>
        <dd className="pt-1 text-right">
          <Amount paise={cart.totals.total_paise} className="display text-lg" />
        </dd>
      </dl>
      <p className="text-sm text-muted">{t.payAtCounter}</p>

      {error !== null && (
        <Notice tone="alert">
          <p>{errorText(t, error)}</p>
          {missing.length > 0 && (
            <ul className="mt-1 font-semibold">
              {missing.map((x) => (
                <li key={x.name_en}>
                  {name(x)}: {x.left ? t.onlyLeft(x.left) : t.ranOut}
                </li>
              ))}
            </ul>
          )}
        </Notice>
      )}
      <Button look="primary" big busy={busy} disabled={gone || wanted.size > 0} onClick={send}>
        {busy ? t.sending : t.sendOrder(rupees(cart.totals.total_paise))}
      </Button>
    </div>
  );
}
