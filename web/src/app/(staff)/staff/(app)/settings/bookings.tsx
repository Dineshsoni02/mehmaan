"use client";

import { useState } from "react";
import { Button, Field, inputClass, Notice, Switch, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { clock, minutesOf } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { BookingRules } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useResource } from "../shell";

const DAY = 24 * 60;

export function BookingSettings({ owner }: { owner: boolean }) {
  const { t } = useLang();
  const toast = useToast();
  const rules = useResource((signal) => api("/api/staff/booking-rules", { schema: BookingRules, signal }));
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const now = rules.data;
  if (!now) return rules.error ? <Notice tone="alert">{errorText(t, rules.error)}</Notice> : null;
  const on = enabled ?? now.enabled;

  async function save(form: FormData) {
    const opens_min = minutesOf(String(form.get("opens")));
    const closes = minutesOf(String(form.get("closes")));
    setBusy(true);
    setError(null);
    try {
      rules.setData(
        await api("/api/staff/booking-rules", {
          method: "PUT",
          schema: BookingRules,
          body: {
            enabled: on,
            opens_min,
            // Closing at or before the opening time means the night after.
            closes_min: closes <= opens_min ? closes + DAY : closes,
            closed_weekdays: form.getAll("closed").map(Number),
            max_party: Number(form.get("party")),
            stay_min: Number(form.get("stay")),
          },
        }),
      );
      toast(t.saved);
    } catch (e) {
      setError(e);
    }
    setBusy(false);
  }

  return (
    <form
      aria-labelledby="booking-rules"
      className="flex flex-col gap-5 rounded-lg bg-surface p-5"
      onSubmit={(event) => {
        event.preventDefault();
        void save(new FormData(event.currentTarget));
      }}
    >
      <div className="flex items-center justify-between gap-4">
        <h2 id="booking-rules" className="font-semibold">
          {t.takeBookings}
        </h2>
        <Switch checked={on} onChange={setEnabled} label={t.takeBookings} disabled={!owner} />
      </div>
      <Notice>{t.bookingsNoMessage}</Notice>
      <fieldset disabled={!owner} className="flex flex-col gap-5">
        <div className="grid grid-cols-2 gap-3">
          <Field label={t.bookingOpens}>
            {(p) => <input {...p} name="opens" type="time" required defaultValue={clock(now.opens_min)} className={inputClass} />}
          </Field>
          <Field label={t.bookingCloses}>
            {(p) => <input {...p} name="closes" type="time" required defaultValue={clock(now.closes_min)} className={inputClass} />}
          </Field>
        </div>
        <fieldset>
          <legend className="pb-2 text-sm font-semibold">{t.closedOn}</legend>
          <div className="grid grid-cols-2 gap-x-3">
            {t.weekdays.map((label, i) => (
              <label key={label} className="flex min-h-11 cursor-pointer items-center gap-3">
                <input type="checkbox" name="closed" value={i + 1} defaultChecked={now.closed_weekdays.includes(i + 1)} className="size-5 accent-leaf" />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        <Field label={t.bookingMaxParty} hint={t.bookingMaxPartyHint}>
          {(p) => <input {...p} name="party" type="number" min={1} max={50} required defaultValue={now.max_party} className={inputClass} />}
        </Field>
        <Field label={t.bookingStay}>
          {(p) => (
            <input {...p} name="stay" type="number" min={30} max={360} step={15} required defaultValue={now.stay_min} className={inputClass} />
          )}
        </Field>
        {error !== null && <Notice tone="alert">{errorText(t, error)}</Notice>}
        {owner && (
          <Button type="submit" look="primary" busy={busy}>
            {t.save}
          </Button>
        )}
      </fieldset>
    </form>
  );
}
