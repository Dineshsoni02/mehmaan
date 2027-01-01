"use client";

import { useState } from "react";
import { Blank, Button, Field, IconButton, inputClass, Notice, Switch, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { AssistantSettings, Policies, type Policy } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useResource } from "../shell";

/** The owner's own switch. It works at once, also for chats that are open. */
export function AssistantSwitch({ owner }: { owner: boolean }) {
  const { t } = useLang();
  const toast = useToast();
  const state = useResource((signal) => api("/api/staff/assistant", { schema: AssistantSettings, signal }));
  const [busy, setBusy] = useState(false);
  const now = state.data;
  if (!now) return state.error ? <Notice tone="alert">{errorText(t, state.error)}</Notice> : null;

  async function flip(enabled: boolean) {
    setBusy(true);
    try {
      state.setData(await api("/api/staff/assistant", { method: "PUT", body: { enabled }, schema: AssistantSettings }));
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
    setBusy(false);
  }

  return (
    <section className="rounded-lg bg-surface p-5">
      <div className="flex items-center justify-between gap-4">
        <h2 className="font-semibold">{t.assistantSwitch}</h2>
        <Switch checked={now.enabled} onChange={flip} label={t.assistantSwitch} disabled={!owner || busy} />
      </div>
      <p role="status" className="text-sm text-muted">
        {now.configured ? t.assistantState[now.status] : t.assistantNotSetUp}
      </p>
      {now.configured && (
        <p className="tnum pt-1 text-sm text-muted">
          {t.assistantSpent((now.spent_today_usd_cents / 100).toFixed(2), (now.cap_usd_cents / 100).toFixed(2))}
        </p>
      )}
    </section>
  );
}

/** Keys of texts added on this page start here, so they open for writing. */
const FIRST_NEW = 1000;
const empty: Policy = { title_en: "", title_hi: "", body_en: "", body_hi: "" };

export function HouseInfo({ owner }: { owner: boolean }) {
  const { t, lang } = useLang();
  const toast = useToast();
  const [list, setList] = useState<(Policy & { key: number })[] | null>(null);
  const [nextKey, setNextKey] = useState(FIRST_NEW);
  const [busy, setBusy] = useState(false);
  const loaded = useResource(async (signal) => {
    const { policies } = await api("/api/staff/policies", { schema: Policies, signal });
    setList(policies.map((p, key) => ({ ...p, key })));
    return policies;
  });
  if (!list) {
    return loaded.error ? (
      <Blank icon="offline" text={errorText(t, loaded.error)} action={<Button onClick={loaded.reload}>{t.retry}</Button>} />
    ) : null;
  }

  const change = (key: number, field: keyof Policy, value: string) =>
    setList(list.map((p) => (p.key === key ? { ...p, [field]: value } : p)));

  async function save() {
    setBusy(true);
    try {
      await api("/api/staff/policies", {
        method: "PUT",
        schema: Policies,
        body: {
          policies: (list ?? []).map(({ title_en, title_hi, body_en, body_hi }) => ({ title_en, title_hi, body_en, body_hi })),
        },
      });
      toast(t.saved);
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
    setBusy(false);
  }

  return (
    <form
      aria-labelledby="house-info"
      className="flex flex-col gap-4 rounded-lg bg-surface p-5"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <div>
        <h2 id="house-info" className="font-semibold">
          {t.houseInfo}
        </h2>
        <p className="text-sm text-muted">{t.houseInfoHint}</p>
      </div>
      {list.map((policy) => {
        const title = (lang === "hi" && policy.title_hi) || policy.title_en;
        return (
          <details key={policy.key} open={policy.key >= FIRST_NEW} className="rounded-md border border-line px-3">
            <summary className="optical min-h-12 cursor-pointer content-center font-semibold">{title || t.addInfo}</summary>
            <fieldset disabled={!owner} className="flex flex-col gap-3 pb-3">
              {(
                [
                  ["title_en", t.infoTitleEn],
                  ["title_hi", t.infoTitleHi],
                  ["body_en", t.infoBodyEn],
                  ["body_hi", t.infoBodyHi],
                ] as const
              ).map(([field, label]) => (
                <Field key={field} label={label}>
                  {(p) =>
                    field.startsWith("title") ? (
                      <input
                        {...p}
                        required
                        maxLength={80}
                        value={policy[field]}
                        onChange={(e) => change(policy.key, field, e.target.value)}
                        className={inputClass}
                      />
                    ) : (
                      <textarea
                        {...p}
                        required
                        rows={3}
                        maxLength={600}
                        value={policy[field]}
                        onChange={(e) => change(policy.key, field, e.target.value)}
                        className={inputClass}
                      />
                    )
                  }
                </Field>
              ))}
              {owner && (
                <IconButton
                  icon="trash"
                  label={t.removeInfo(title)}
                  className="self-end"
                  onClick={() => setList(list.filter((p) => p.key !== policy.key))}
                />
              )}
            </fieldset>
          </details>
        );
      })}
      {owner && (
        <div className="grid grid-cols-2 gap-2">
          <Button
            disabled={list.length >= 20}
            onClick={() => {
              setList([...list, { ...empty, key: nextKey }]);
              setNextKey(nextKey + 1);
            }}
          >
            {t.addInfo}
          </Button>
          <Button type="submit" look="primary" busy={busy}>
            {t.save}
          </Button>
        </div>
      )}
    </form>
  );
}
