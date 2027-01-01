"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { z } from "zod";
import { Stepper } from "@/components/stepper";
import { Blank, Button, Field, inputClass, LanguageButton, Notice, ThemeButton } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { addDays, timeIn } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { BookingRules, Slots } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

const Link = z.object({ token: z.string() });
const MAX_PARTY = 50;

export function BookForm({
  slug,
  rules,
  wish,
}: {
  slug: string;
  rules: BookingRules | null;
  wish: { party: number; day?: string; at?: string };
}) {
  const { t, lang } = useLang();
  const router = useRouter();
  const last = rules ? addDays(rules.today, rules.days_ahead) : "";
  const [party, setParty] = useState(wish.party);
  const [day, setDay] = useState(wish.day && rules && wish.day >= rules.today && wish.day <= last ? wish.day : (rules?.today ?? ""));
  const [at, setAt] = useState<string | null>(wish.at ?? null);
  const [slots, setSlots] = useState<{ for: string; list: Slots["slots"] } | null>(null);
  const [turn, setTurn] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // One key for one wish: sent again after a lost answer, it is still one booking.
  const sent = useRef<{ body: string; key: string } | null>(null);
  const chosen = useRef(wish.day !== undefined);
  const wanted = `${day} ${party} ${turn}`;
  const open = rules?.enabled ?? false;

  useEffect(() => {
    if (!open || !day) return;
    const stop = new AbortController();
    const wait = setTimeout(() => {
      api(`/api/public/${encodeURIComponent(slug)}/slots?day=${day}&party=${party}`, { schema: Slots, signal: stop.signal })
        .then(({ slots: list }) => {
          if (list.length === 0 && day === rules?.today && !chosen.current) {
            setDay(addDays(day, 1)); // too late for today, so start with tomorrow
            return;
          }
          setSlots({ for: wanted, list });
          setAt((now) => list.find((s) => s.free && now && Date.parse(s.starts_at) === Date.parse(now))?.starts_at ?? null);
        })
        .catch((e) => {
          if (!stop.signal.aborted) setError(e);
        });
    }, 250);
    return () => {
      clearTimeout(wait);
      stop.abort();
    };
  }, [slug, day, party, wanted, open, rules?.today]);

  if (!rules || !open) {
    return (
      <main className="grid min-h-dvh place-items-center">
        <Blank icon="calendar" text={rules ? t.bookingsOffPublic : t.bookingsNotFound} />
      </main>
    );
  }
  const list = slots?.for === wanted ? slots.list : null;

  async function send(form: FormData) {
    const body = { starts_at: at, party_size: party, name: form.get("name"), phone: form.get("phone"), lang };
    const same = JSON.stringify(body);
    if (sent.current?.body !== same) sent.current = { body: same, key: crypto.randomUUID() };
    setBusy(true);
    setError(null);
    try {
      const { token } = await api(`/api/public/${encodeURIComponent(slug)}/bookings`, { body, key: sent.current.key, schema: Link });
      router.replace(`/booking/${token}`);
    } catch (e) {
      setError(e);
      setBusy(false);
      if (e instanceof ApiError && e.code.startsWith("booking_")) setTurn((n) => n + 1);
    }
  }

  return (
    <main className="mx-auto flex max-w-lg flex-col gap-6 px-5 py-5">
      <header className="flex items-start justify-between gap-3">
        <div>
          <p className="text-muted">{lang === "hi" ? rules.restaurant_hi : rules.restaurant_en}</p>
          <h1 className="display text-2xl">{t.bookTable}</h1>
        </div>
        <div className="flex shrink-0">
          <LanguageButton />
          <ThemeButton cookie="mh_theme" />
        </div>
      </header>
      <form
        className="flex flex-col gap-6"
        onSubmit={(event) => {
          event.preventDefault();
          void send(new FormData(event.currentTarget));
        }}
      >
        <div className="flex items-center justify-between gap-4">
          <span className="font-semibold">{t.howMany}</span>
          <div className="w-36 shrink-0">
            <Stepper name={t.howMany} quantity={party} max={MAX_PARTY} onChange={(n) => setParty(Math.max(1, n))} />
          </div>
        </div>
        {party > rules.max_party && <Notice>{t.largeParty}</Notice>}
        <Field label={t.day}>
          {(p) => (
            <input
              {...p}
              type="date"
              required
              min={rules.today}
              max={last}
              value={day}
              onChange={(e) => {
                chosen.current = true;
                if (e.target.value) setDay(e.target.value);
              }}
              className={inputClass}
            />
          )}
        </Field>
        <fieldset>
          <legend className="pb-2 font-semibold">{t.time}</legend>
          {!list ? (
            <p role="status" className="min-h-12 text-muted">
              {error ? "" : t.loading}
            </p>
          ) : list.length === 0 ? (
            <p role="status" className="min-h-12 text-muted">
              {t.noTimes}
            </p>
          ) : (
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
              {list.map((slot) => (
                <label
                  key={slot.starts_at}
                  className={`tnum optical relative flex min-h-12 items-center justify-center rounded-md border text-sm font-semibold has-focus-visible:outline-3 has-focus-visible:outline-offset-2 ${
                    at === slot.starts_at
                      ? "border-leaf bg-leaf text-on-leaf"
                      : slot.free
                        ? "cursor-pointer border-control bg-surface"
                        : "border-line text-muted line-through"
                  }`}
                >
                  <input
                    type="radio"
                    name="at"
                    required
                    disabled={!slot.free}
                    checked={at === slot.starts_at}
                    onChange={() => setAt(slot.starts_at)}
                    className="sr-only"
                  />
                  {timeIn(slot.starts_at, rules.timezone, lang)}
                  {!slot.free && <span className="sr-only"> {t.taken}</span>}
                </label>
              ))}
            </div>
          )}
        </fieldset>
        <Field label={t.yourName}>
          {(p) => <input {...p} name="name" required minLength={2} maxLength={60} autoComplete="name" className={inputClass} />}
        </Field>
        <Field label={t.yourPhone} hint={t.phoneHint}>
          {(p) => (
            <input {...p} name="phone" type="tel" required maxLength={30} autoComplete="tel" inputMode="tel" className={inputClass} />
          )}
        </Field>
        {error !== null && (
          <Notice tone="alert">{error instanceof ApiError && error.code === "invalid" ? t.phoneInvalid : errorText(t, error)}</Notice>
        )}
        <Button type="submit" look="primary" big busy={busy} disabled={!at}>
          {t.askForTable}
        </Button>
        <p className="text-sm text-muted">{t.bookingPrivacy(rules.retain_days)}</p>
      </form>
    </main>
  );
}
