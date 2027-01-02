"use client";

import { copyText } from "@/lib/browser";
import { useEffect, useState } from "react";
import { z } from "zod";
import { Icon } from "@/components/icons";
import { Blank, Button, Notice, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { dayIn, dayLabel, timeIn } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { BookingRules, StaffBookings, type StaffBooking } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useBoard } from "../live-board";
import { useMe, useResource } from "../shell";

const Phone = z.object({ phone: z.string() });

export default function BookingsPage() {
  const { t, lang } = useLang();
  const toast = useToast();
  const me = useMe();
  const { cursor } = useBoard();
  const list = useResource((signal) => api("/api/staff/bookings", { schema: StaffBookings, signal }));
  const rules = useResource((signal) => api("/api/staff/booking-rules", { schema: BookingRules, signal }));
  const { reload } = list;

  // The board hears of every change, and a booking is one.
  useEffect(() => {
    if (cursor) reload();
  }, [cursor, reload]);

  if (!list.data || !rules.data) {
    const error = list.error ?? rules.error;
    return error ? (
      <Blank
        icon="offline"
        text={errorText(t, error)}
        action={
          <Button
            onClick={() => {
              list.reload();
              rules.reload();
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
  const { bookings, timezone } = list.data;
  const waiting = bookings.filter((b) => b.status === "requested");
  const days = new Map<string, StaffBooking[]>();
  for (const b of bookings.filter((x) => x.status === "confirmed")) {
    const day = dayIn(b.starts_at, timezone);
    days.set(day, [...(days.get(day) ?? []), b]);
  }

  async function share() {
    try {
      await copyText(new URL(`/book/${me.slug}`, location.href).href);
      toast(t.copied);
    } catch {
      toast(t.errors.unavailable, "alert");
    }
  }

  const row = (b: StaffBooking) => <BookingRow key={b.id} booking={b} timezone={timezone} onChanged={reload} />;
  return (
    <main className="mx-auto max-w-3xl px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4">
        <h1 className="display text-xl">{t.bookings}</h1>
        {rules.data.enabled && (
          <Button onClick={share}>
            <Icon name="copy" size={18} /> {t.copyBookingLink}
          </Button>
        )}
      </div>
      {!rules.data.enabled && (
        <div className="pb-4">
          <Notice>{t.bookingsAreOff}</Notice>
        </div>
      )}
      {waiting.length > 0 && (
        <section aria-labelledby="to-answer" className="pb-8">
          <h2 id="to-answer" className="pb-2 font-semibold">
            {t.bookingsToAnswer}
          </h2>
          <ul className="flex flex-col gap-3">{waiting.map(row)}</ul>
        </section>
      )}
      {waiting.length === 0 && days.size === 0 && <Blank icon="calendar" text={t.bookingsNone} />}
      {[...days].map(([day, rows]) => (
        <section key={day} aria-labelledby={`day-${day}`} className="pb-6">
          <h2 id={`day-${day}`} className="pb-2 font-semibold">
            {dayLabel(day, lang)}
          </h2>
          <ul className="flex flex-col gap-3">{rows.map(row)}</ul>
        </section>
      ))}
    </main>
  );
}

function BookingRow({ booking, timezone, onChanged }: { booking: StaffBooking; timezone: string; onChanged: () => void }) {
  const { t, lang } = useLang();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const [phone, setPhone] = useState<string | null>(null);
  const asked = booking.status === "requested";
  const time = timeIn(booking.starts_at, timezone, lang);

  async function decide(status: "confirmed" | "declined" | "cancelled") {
    setBusy(true);
    try {
      await api(`/api/staff/bookings/${booking.id}/decide`, { body: { status } });
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
    onChanged();
    setBusy(false);
    setSure(false);
  }

  async function show() {
    try {
      setPhone((await api(`/api/staff/bookings/${booking.id}/phone`, { schema: Phone })).phone);
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
  }

  return (
    <li className="flex flex-col gap-3 rounded-lg bg-surface p-4">
      <div className="flex items-baseline justify-between gap-3">
        <p className="display tnum text-xl">
          {asked && <span className="block text-base">{dayLabel(dayIn(booking.starts_at, timezone), lang)}</span>}
          {time}
        </p>
        <p className="text-right font-semibold">
          {t.guestsN(booking.party_size)}
          <span className="block text-sm font-normal text-muted">{booking.table ? t.table(booking.table) : t.noTableHeld}</span>
        </p>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <p className="min-w-0 break-words">{booking.name}</p>
        {phone ? (
          <a href={`tel:${phone}`} className="tnum optical inline-flex min-h-11 items-center font-semibold underline">
            {phone}
          </a>
        ) : (
          <Button onClick={show}>
            <span className="tnum">{booking.phone_masked}</span> {t.showPhone}
          </Button>
        )}
      </div>
      {asked ? (
        <div className="grid grid-cols-2 gap-2">
          <Button look="primary" big busy={busy} aria-label={`${t.confirmBooking}: ${booking.name}`} onClick={() => decide("confirmed")}>
            <Icon name="check" size={20} /> {t.confirmBooking}
          </Button>
          <Button big disabled={busy} aria-label={`${t.declineBooking}: ${booking.name}`} onClick={() => decide("declined")}>
            {t.declineBooking}
          </Button>
        </div>
      ) : sure ? (
        <div role="group" aria-label={t.cancelBookingSure} className="grid grid-cols-2 gap-2">
          <p className="col-span-2 font-semibold">{t.cancelBookingSure}</p>
          <Button look="danger" busy={busy} onClick={() => decide("cancelled")}>
            {t.cancelBooking}
          </Button>
          <Button onClick={() => setSure(false)}>{t.keepBooking}</Button>
        </div>
      ) : (
        <Button className="self-start" aria-label={`${t.cancelBooking}: ${booking.name}`} onClick={() => setSure(true)}>
          {t.cancelBooking}
        </Button>
      )}
    </li>
  );
}
