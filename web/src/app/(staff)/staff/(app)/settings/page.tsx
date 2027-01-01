"use client";

import { useState } from "react";
import { Blank, Button, Field, inputClass, Notice, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { Settings } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useMe, useResource } from "../shell";
import { AssistantSwitch, HouseInfo } from "./assistant";
import { BookingSettings } from "./bookings";

export default function SettingsPage() {
  const { t } = useLang();
  const owner = useMe().role === "owner";
  const toast = useToast();
  const settings = useResource((signal) => api("/api/staff/settings", { schema: Settings, signal }));
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (!settings.data) {
    return settings.error ? (
      <Blank icon="offline" text={errorText(t, settings.error)} action={<Button onClick={settings.reload}>{t.retry}</Button>} />
    ) : (
      <p role="status" className="p-6">
        {t.loading}
      </p>
    );
  }
  const now = settings.data;
  return (
    <main className="mx-auto flex max-w-lg flex-col gap-4 px-4 py-4">
      <h1 className="display text-xl">{t.settings}</h1>
      {!owner && <Notice>{t.ownerOnlyNote}</Notice>}
      <AssistantSwitch owner={owner} />
      <form
        className="flex flex-col gap-5 rounded-lg bg-surface p-5"
        onSubmit={async (event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          setBusy(true);
          setError(null);
          try {
            settings.setData(
              await api("/api/staff/settings", {
                method: "PUT",
                body: {
                  accept_timeout_s: Number(form.get("minutes")) * 60,
                  flag_items: Number(form.get("items")),
                  flag_value_paise: Number(form.get("value")) * 100,
                  approval_timeout_s: Number(form.get("decide")) * 60,
                  goodwill_limit_paise: Number(form.get("goodwill")) * 100,
                  high_value_paise: Number(form.get("high")) * 100,
                },
                schema: Settings,
              }),
            );
            toast(t.saved);
          } catch (e) {
            setError(e);
          }
          setBusy(false);
        }}
      >
        <fieldset disabled={!owner} className="flex flex-col gap-5">
          <Field label={t.timeoutLabel} hint={t.timeoutHint}>
            {(p) => (
              <input {...p} name="minutes" type="number" min={1} max={60} required defaultValue={Math.round(now.accept_timeout_s / 60)} className={inputClass} />
            )}
          </Field>
          <Field label={t.flagItemsLabel}>
            {(p) => <input {...p} name="items" type="number" min={1} max={500} required defaultValue={now.flag_items} className={inputClass} />}
          </Field>
          <Field label={t.flagValueLabel}>
            {(p) => (
              <input {...p} name="value" type="number" min={1} max={1000000} required defaultValue={Math.round(now.flag_value_paise / 100)} className={inputClass} />
            )}
          </Field>
          <Field label={t.decideLabel} hint={t.decideHint}>
            {(p) => (
              <input {...p} name="decide" type="number" min={1} max={60} required defaultValue={Math.round(now.approval_timeout_s / 60)} className={inputClass} />
            )}
          </Field>
          <Field label={t.goodwillLabel} hint={t.goodwillHint}>
            {(p) => (
              <input {...p} name="goodwill" type="number" min={0} max={10000} required defaultValue={Math.round(now.goodwill_limit_paise / 100)} className={inputClass} />
            )}
          </Field>
          <Field label={t.highValueLabel}>
            {(p) => (
              <input {...p} name="high" type="number" min={1} max={1000000} required defaultValue={Math.round(now.high_value_paise / 100)} className={inputClass} />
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
      <BookingSettings owner={owner} />
      <HouseInfo owner={owner} />
    </main>
  );
}
