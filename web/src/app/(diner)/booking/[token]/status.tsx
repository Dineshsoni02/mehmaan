"use client";

import { useEffect, useState } from "react";
import { Icon, type IconName } from "@/components/icons";
import { Blank, Button, LanguageButton, Notice, ThemeButton, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { dayIn, dayLabel, timeIn } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { OwnBooking } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

const ICONS: Record<OwnBooking["status"], IconName> = {
  requested: "clock",
  confirmed: "check",
  declined: "alert",
  cancelled: "close",
  expired: "clock",
};

export function BookingStatus({ token, initial }: { token: string; initial: OwnBooking | null }) {
  const { t, lang } = useLang();
  const toast = useToast();
  const [booking, setBooking] = useState(initial);
  const [sure, setSure] = useState(false);
  const [erasing, setErasing] = useState(false);
  const [erased, setErased] = useState(false);
  const [busy, setBusy] = useState(false);
  const path = `/api/bookings/${encodeURIComponent(token)}`;
  const waiting = booking?.status === "requested";

  // The guest keeps this page open to see the answer. Ask gently, and only while looked at.
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void api(path, { schema: OwnBooking }).then(setBooking, () => {});
    }, 10_000);
    return () => clearInterval(timer);
  }, [waiting, path]);

  if (erased) {
    return (
      <main className="grid min-h-dvh place-items-center">
        <Blank icon="check" text={t.bookingErased} />
      </main>
    );
  }
  if (!booking) {
    return (
      <main className="grid min-h-dvh place-items-center">
        <Blank icon="calendar" text={t.bookingNotFound} action={<Button onClick={() => location.reload()}>{t.retry}</Button>} />
      </main>
    );
  }

  async function erase() {
    setBusy(true);
    try {
      await api(path, { method: "DELETE" });
      setErased(true);
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
    setBusy(false);
  }

  async function cancel() {
    setBusy(true);
    try {
      setBooking(await api(`${path}/cancel`, { method: "POST", schema: OwnBooking }));
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
    setBusy(false);
    setSure(false);
  }

  const open = booking.status === "requested" || booking.status === "confirmed";
  return (
    <main className="mx-auto flex max-w-lg flex-col gap-6 px-5 py-5">
      <header className="flex items-start justify-between gap-3">
        <div>
          <p className="text-muted">{lang === "hi" ? booking.restaurant_hi : booking.restaurant_en}</p>
          <h1 className="display text-2xl">{t.yourBooking}</h1>
        </div>
        <div className="flex shrink-0">
          <LanguageButton />
          <ThemeButton cookie="mh_theme" />
        </div>
      </header>
      <section className="rounded-lg border border-line bg-surface p-5">
        <div role="status" className="flex items-center gap-3 pb-4">
          <span
            className={`grid size-12 shrink-0 place-items-center rounded-full ${
              booking.status === "confirmed" ? "bg-leaf text-on-leaf" : waiting ? "bg-haldi text-on-haldi" : "bg-sunken"
            }`}
          >
            <Icon name={ICONS[booking.status]} />
          </span>
          <p className="font-semibold">{t.bookingStatus[booking.status]}</p>
        </div>
        <p className="display text-xl">{dayLabel(dayIn(booking.starts_at, booking.timezone), lang)}</p>
        <p className="display tnum text-3xl">{timeIn(booking.starts_at, booking.timezone, lang)}</p>
        <p className="pt-1">{t.guestsN(booking.party_size)}</p>
      </section>
      {waiting && !booking.with_table && <Notice>{t.largePartyAsked}</Notice>}
      {open && <p className="text-sm text-muted">{t.keepThisLink}</p>}
      {open && !sure && (
        <Button className="self-start" onClick={() => setSure(true)}>
          {t.cancelBooking}
        </Button>
      )}
      {open && sure && (
        <div role="group" aria-label={t.cancelBookingSure}>
          <p className="pb-2 font-semibold">{t.cancelBookingSure}</p>
          <div className="grid grid-cols-2 gap-2">
            <Button look="danger" busy={busy} onClick={cancel}>
              {t.cancelBooking}
            </Button>
            <Button onClick={() => setSure(false)}>{t.keepBooking}</Button>
          </div>
        </div>
      )}
      <div className="border-t border-line pt-4">
        {erasing ? (
          <div role="group" aria-label={t.eraseBooking}>
            <p className="pb-2 font-semibold">{t.eraseBookingSure}</p>
            <div className="grid grid-cols-2 gap-2">
              <Button look="danger" busy={busy} onClick={erase}>
                {t.forgetYes}
              </Button>
              <Button onClick={() => setErasing(false)}>{t.forgetNo}</Button>
            </div>
          </div>
        ) : (
          <Button look="plain" className="-ml-4" onClick={() => setErasing(true)}>
            <Icon name="trash" size={18} /> {t.eraseBooking}
          </Button>
        )}
      </div>
    </main>
  );
}
