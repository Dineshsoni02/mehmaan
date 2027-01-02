"use client";

import { newId } from "@/lib/browser";
import { useState } from "react";
import { z } from "zod";
import { Blank, Button, Field, inputClass, Notice, Sheet, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { parseRupees, plainAmount, rupees } from "@/lib/money";
import { Offer, StaffMenu, type Category } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useBoard } from "../live-board";
import { useMe, useResource } from "../shell";

export default function OffersPage() {
  const { t, lang, name } = useLang();
  const owner = useMe().role === "owner";
  const { now } = useBoard();
  const offers = useResource((signal) => api("/api/staff/offers", { schema: z.array(Offer), signal }));
  const menu = useResource((signal) => api("/api/staff/menu", { schema: StaffMenu, signal }));
  const [editing, setEditing] = useState<Offer | "new" | null>(null);

  const error = offers.error ?? menu.error;
  if (!offers.data || !menu.data) {
    return error ? (
      <Blank
        icon="offline"
        text={errorText(t, error)}
        action={
          <Button
            onClick={() => {
              offers.reload();
              menu.reload();
            }}
          >
            {t.retry}
          </Button>
        }
      />
    ) : (
      <p role="status" className="p-6">
        {t.loading}
      </p>
    );
  }
  const { categories } = menu.data;
  const day = new Intl.DateTimeFormat(lang === "hi" ? "hi-IN" : "en-IN", { dateStyle: "medium", timeStyle: "short" });
  const stateOf = (o: Offer) =>
    !o.active ? "off" : now >= Date.parse(o.ends_at) ? "ended" : now < Date.parse(o.starts_at) ? "planned" : "running";

  return (
    <main className="mx-auto max-w-4xl px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4">
        <h1 className="display text-xl">{t.offers}</h1>
        {owner && (
          <Button look="primary" onClick={() => setEditing("new")}>
            {t.addOffer}
          </Button>
        )}
      </div>
      {offers.data.length === 0 && <Blank icon="tag" text={t.noOffers} />}
      <ul className="grid gap-3 sm:grid-cols-2">
        {offers.data.map((offer) => {
          const state = stateOf(offer);
          const category = categories.find((c) => c.id === offer.category_id);
          return (
            <li key={offer.id} className="flex flex-col gap-3 rounded-lg bg-surface p-4">
              <div>
                <p
                  className={`optical mb-2 inline-block rounded-sm px-2 pb-0.5 text-xs font-semibold ${state === "running" ? "bg-leaf text-on-leaf" : "bg-sunken"}`}
                >
                  {t.offerState[state]}
                </p>
                <h2 className="display text-lg">{name(offer)}</h2>
                <p className="text-sm">
                  {[
                    offer.percent_bp ? t.offerPercent(String(offer.percent_bp / 100)) : t.offerAmount(rupees(offer.amount_paise ?? 0)),
                    offer.max_discount_paise && t.offerMost(rupees(offer.max_discount_paise)),
                    offer.min_subtotal_paise > 0 && t.offerFrom(rupees(offer.min_subtotal_paise)),
                    category ? name(category) : t.wholeMenu,
                  ]
                    .filter(Boolean)
                    .join(", ")}
                </p>
                <p className="tnum pt-1 text-sm text-muted">
                  {day.format(Date.parse(offer.starts_at))} – {day.format(Date.parse(offer.ends_at))}
                </p>
              </div>
              {owner && (
                <Button className="mt-auto" aria-label={`${t.editOffer}: ${name(offer)}`} onClick={() => setEditing(offer)}>
                  {t.editOffer}
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      <Sheet
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === "new" ? t.addOffer : t.editOffer}
        wide
      >
        {editing && (
          <OfferForm
            offer={editing === "new" ? null : editing}
            categories={categories}
            onSaved={() => {
              setEditing(null);
              offers.reload();
            }}
          />
        )}
      </Sheet>
    </main>
  );
}

/** What a date-and-time field wants: the device's own time, which is the restaurant's. */
function localTime(at: number): string {
  const d = new Date(at);
  return new Date(at - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function OfferForm({ offer, categories, onSaved }: { offer: Offer | null; categories: Category[]; onSaved: () => void }) {
  const { t, name } = useLang();
  const toast = useToast();
  const [kind, setKind] = useState(offer?.amount_paise ? "amount" : "percent");
  const [active, setActive] = useState(offer?.active ?? true);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(() => newId());
  const [start] = useState(() => (offer ? Date.parse(offer.starts_at) : Date.now()));
  const [end] = useState(() => (offer ? Date.parse(offer.ends_at) : Date.now() + 30 * 86_400_000));

  async function submit(form: FormData) {
    const amount = (field: string) => {
      const text = String(form.get(field)).trim();
      return text === "" ? null : (parseRupees(text) ?? Number.NaN);
    };
    const value = amount("value");
    const most = kind === "percent" ? amount("most") : null;
    const from = amount("from") ?? 0;
    const wrong = !value ? "value" : Number.isNaN(most) ? "most" : Number.isNaN(from) ? "from" : null;
    setInvalid(wrong);
    if (wrong) return;
    setBusy(true);
    setError(null);
    try {
      await api(offer ? `/api/staff/offers/${offer.id}` : "/api/staff/offers", {
        method: offer ? "PUT" : "POST",
        key,
        schema: Offer,
        body: {
          name_en: form.get("name_en"),
          name_hi: form.get("name_hi"),
          // Percent with two decimals at most is the same exact parsing as rupees.
          percent_bp: kind === "percent" ? value : null,
          amount_paise: kind === "amount" ? value : null,
          max_discount_paise: most || null,
          min_subtotal_paise: from,
          category_id: form.get("category") || null,
          starts_at: new Date(String(form.get("starts"))).toISOString(),
          ends_at: new Date(String(form.get("ends"))).toISOString(),
          active,
        },
      });
      toast(t.saved);
      onSaved();
    } catch (e) {
      setError(e);
      setKey(newId());
      setBusy(false);
    }
  }

  const problem = (field: string) => (invalid === field ? t.priceInvalid : undefined);
  return (
    <form
      className="grid gap-4 sm:grid-cols-2"
      onSubmit={(event) => {
        event.preventDefault();
        void submit(new FormData(event.currentTarget));
      }}
    >
      <Field label={t.nameEn}>
        {(p) => <input {...p} name="name_en" required maxLength={80} defaultValue={offer?.name_en} className={inputClass} />}
      </Field>
      <Field label={t.nameHi}>
        {(p) => <input {...p} name="name_hi" lang="hi" required maxLength={80} defaultValue={offer?.name_hi} className={inputClass} />}
      </Field>
      <Field label={t.offerKind}>
        {(p) => (
          <select {...p} value={kind} onChange={(e) => setKind(e.target.value)} className={inputClass}>
            <option value="percent">{t.kindPercent}</option>
            <option value="amount">{t.kindAmount}</option>
          </select>
        )}
      </Field>
      <Field label={kind === "percent" ? t.offerValuePercent : t.offerValueAmount} error={problem("value")}>
        {(p) => (
          <input
            {...p}
            name="value"
            inputMode="decimal"
            required
            defaultValue={offer ? plainAmount(offer.percent_bp ?? offer.amount_paise ?? 0) : ""}
            className={inputClass}
          />
        )}
      </Field>
      {kind === "percent" && (
        <Field label={t.offerMax} error={problem("most")}>
          {(p) => (
            <input
              {...p}
              name="most"
              inputMode="decimal"
              defaultValue={offer?.max_discount_paise ? plainAmount(offer.max_discount_paise) : ""}
              className={inputClass}
            />
          )}
        </Field>
      )}
      <Field label={t.offerMin} error={problem("from")}>
        {(p) => (
          <input {...p} name="from" inputMode="decimal" defaultValue={plainAmount(offer?.min_subtotal_paise ?? 0)} className={inputClass} />
        )}
      </Field>
      <Field label={t.offerSection}>
        {(p) => (
          <select {...p} name="category" defaultValue={offer?.category_id ?? ""} className={inputClass}>
            <option value="">{t.wholeMenu}</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {name(c)}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label={t.offerStarts}>
        {(p) => <input {...p} name="starts" type="datetime-local" required defaultValue={localTime(start)} className={inputClass} />}
      </Field>
      <Field label={t.offerEnds}>
        {(p) => <input {...p} name="ends" type="datetime-local" required defaultValue={localTime(end)} className={inputClass} />}
      </Field>
      <label className="flex min-h-11 items-center gap-3 sm:col-span-2">
        <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} className="size-5 accent-leaf" />
        <span className="optical font-semibold">{t.offerActive}</span>
      </label>
      {error !== null && (
        <div className="sm:col-span-2">
          <Notice tone="alert">{errorText(t, error)}</Notice>
        </div>
      )}
      <Button type="submit" look="primary" big busy={busy} className="sm:col-span-2">
        {t.save}
      </Button>
    </form>
  );
}
