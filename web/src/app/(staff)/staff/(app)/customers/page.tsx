"use client";

import { useState } from "react";
import { Icon } from "@/components/icons";
import { Blank, Button, Field, inputClass, Notice, Sheet, useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { dayIn, dayLabel } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { rupees } from "@/lib/money";
import { CustomerDetail, Customers, Erased, type Customer, type Segment } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { Choices, Tag, Waiting } from "../page-parts";
import { useMe, useResource } from "../shell";

export default function CustomersPage() {
  const { t, lang } = useLang();
  const zone = useMe().timezone;
  const list = useResource((signal) => api("/api/staff/customers", { schema: Customers, signal }));
  const [segment, setSegment] = useState<Segment | "all">("all");
  const [shown, setShown] = useState<Customer[] | null>(null);
  const [open, setOpen] = useState<Customer | null>(null);
  const [erasing, setErasing] = useState(false);
  const toast = useToast();

  if (!list.data) return <Waiting error={list.error} retry={list.reload} />;
  const rows = segment === "all" ? list.data.customers : (shown ?? []);

  async function choose(next: Segment | "all") {
    setSegment(next);
    setShown(null);
    if (next === "all") return;
    try {
      setShown((await api(`/api/staff/customers?segment=${next}`, { schema: Customers })).customers);
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
  }

  function erased(counts: { guests: number; bookings: number }) {
    toast(t.erasedN(counts.guests, counts.bookings));
    setOpen(null);
    setErasing(false);
    setSegment("all");
    list.reload();
  }

  return (
    <main className="mx-auto max-w-4xl px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-2">
        <h1 className="display text-xl">{t.customers}</h1>
        <Button onClick={() => setErasing(true)}>
          <Icon name="trash" size={18} /> {t.eraseNumber}
        </Button>
      </div>
      <p className="pb-4 text-sm text-muted">{t.customersNote}</p>
      {list.data.total === 0 ? (
        <Blank icon="people" text={t.customersNone} />
      ) : (
        <>
          <Choices
            label={t.customers}
            value={segment}
            onChange={choose}
            options={[
              { value: "all" as const, label: `${t.allGuests} ${list.data.total}` },
              ...list.data.segments.map((s) => ({ value: s.segment, label: `${t.segment[s.segment]} ${s.guests}` })),
            ]}
          />
          <p className="min-h-6 py-2 text-sm text-muted">{segment !== "all" && t.segmentWhat[segment]}</p>
          <ul className="grid gap-3 sm:grid-cols-2">
            {rows.map((guest) => (
              <li key={guest.id}>
                <button
                  type="button"
                  onClick={() => setOpen(guest)}
                  className="flex h-full w-full flex-col items-start gap-2 rounded-lg bg-surface p-4 text-left"
                >
                  <span className={`w-full text-base break-words ${guest.name ? "font-semibold" : "text-muted"}`}>{guest.name ?? t.noName}</span>
                  <span className="tnum text-sm">
                    {t.visitsN(guest.visits)}
                    {guest.last_visit_at && `, ${t.lastVisit(dayLabel(dayIn(guest.last_visit_at, zone), lang))}`}
                  </span>
                  <span className="mt-auto flex flex-wrap gap-1.5">
                    {guest.segments.map((s) => (
                      <Tag key={s}>{t.segment[s]}</Tag>
                    ))}
                    {guest.messages && <Tag strong>{t.wantsMessages}</Tag>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={open?.name ?? t.noName}>
        {open && <Guest id={open.id} zone={zone} onErased={erased} />}
      </Sheet>
      <Sheet open={erasing} onClose={() => setErasing(false)} title={t.eraseNumber}>
        {erasing && <EraseNumber onErased={erased} />}
      </Sheet>
    </main>
  );
}

function Guest({ id, zone, onErased }: { id: string; zone: string; onErased: (n: { guests: number; bookings: number }) => void }) {
  const { t, lang, name } = useLang();
  const toast = useToast();
  const guest = useResource((signal) => api(`/api/staff/customers/${id}`, { schema: CustomerDetail, signal }));
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const g = guest.data;
  if (!g) return <Waiting error={guest.error} retry={guest.reload} />;
  const day = (moment: string) => dayLabel(dayIn(moment, zone), lang);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    try {
      await work();
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
    setBusy(false);
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <p className="tnum">
          {t.visitsN(g.visits)}
          {g.last_visit_at && `, ${t.lastVisit(day(g.last_visit_at))}`}
        </p>
        <p className="tnum">{t.spent(rupees(g.spent_paise))}</p>
        <p className="tnum">{g.phone_masked ? `${g.phone_masked}, ${t.wantsMessages.toLocaleLowerCase()}` : t.noMessages}</p>
        {g.diet === "veg" && <p>{t.prefersVeg}</p>}
      </div>
      {g.favourites.length > 0 && (
        <section aria-labelledby="likes">
          <h3 id="likes" className="pb-1 font-semibold">
            {t.likes}
          </h3>
          <ul>
            {g.favourites.map((f) => (
              <li key={f.name_en} className="tnum flex justify-between gap-3">
                {name(f)} <span className="shrink-0 text-muted">{t.portionsN(f.quantity)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          const notes = String(new FormData(event.currentTarget).get("notes"));
          void run(async () => {
            await api(`/api/staff/customers/${id}/notes`, { method: "PUT", body: { notes } });
            toast(t.saved);
          });
        }}
      >
        <Field label={t.ownerNotes} hint={t.ownerNotesHint}>
          {(p) => <textarea {...p} name="notes" rows={3} maxLength={500} defaultValue={g.notes} className={inputClass} />}
        </Field>
        <Button type="submit" busy={busy && !sure} className="self-start">
          {t.save}
        </Button>
      </form>
      <section aria-labelledby="consents">
        <h3 id="consents" className="pb-1 font-semibold">
          {t.consentLog}
        </h3>
        <ul className="text-sm">
          {g.consents.map((c, i) => (
            <li key={i} className="flex flex-wrap justify-between gap-x-3">
              <span>
                {t.consentPurpose[c.purpose]}: <strong>{c.granted ? t.consentYes : t.consentNo}</strong>
              </span>
              <span className="text-muted">{day(c.at)}</span>
            </li>
          ))}
        </ul>
      </section>
      <div className="border-t border-line pt-4">
        {sure ? (
          <div role="group" aria-label={t.eraseGuest}>
            <p className="pb-2 font-semibold">{t.eraseGuestSure}</p>
            <div className="grid grid-cols-2 gap-2">
              <Button
                look="danger"
                busy={busy}
                onClick={() => run(async () => onErased(await api(`/api/staff/customers/${id}`, { method: "DELETE", schema: Erased })))}
              >
                {t.forgetYes}
              </Button>
              <Button onClick={() => setSure(false)}>{t.forgetNo}</Button>
            </div>
          </div>
        ) : (
          <Button onClick={() => setSure(true)}>
            <Icon name="trash" size={18} /> {t.eraseGuest}
          </Button>
        )}
      </div>
    </div>
  );
}

function EraseNumber({ onErased }: { onErased: (n: { guests: number; bookings: number }) => void }) {
  const { t } = useLang();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const wrong = error instanceof ApiError && error.code === "invalid";
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={async (event) => {
        event.preventDefault();
        const phone = String(new FormData(event.currentTarget).get("phone"));
        setBusy(true);
        setError(null);
        try {
          onErased(await api("/api/staff/erase-number", { body: { phone }, schema: Erased }));
        } catch (e) {
          setError(e);
          setBusy(false);
        }
      }}
    >
      <p className="text-sm text-muted">{t.eraseNumberHint}</p>
      <Field label={t.yourPhone} error={wrong ? t.phoneInvalid : undefined}>
        {(p) => <input {...p} name="phone" type="tel" required maxLength={30} autoComplete="off" className={inputClass} />}
      </Field>
      {error !== null && !wrong && <Notice tone="alert">{errorText(t, error)}</Notice>}
      <Notice tone="alert">{t.eraseGuestSure}</Notice>
      <Button type="submit" look="danger" big busy={busy}>
        {t.eraseNumberDo}
      </Button>
    </form>
  );
}
