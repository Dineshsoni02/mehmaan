"use client";

import { copyText } from "@/lib/browser";
import { useState } from "react";
import { z } from "zod";
import { Icon } from "@/components/icons";
import { Blank, Button, Field, inputClass, Notice, Sheet, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { dayIn, dayLabel } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { AssistantSettings, Customers, Draft, Offer, SEGMENTS } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useBoard } from "../live-board";
import { Tag, Waiting } from "../page-parts";
import { useMe, useResource } from "../shell";

export default function MessagesPage() {
  const { t } = useLang();
  const drafts = useResource((signal) => api("/api/staff/drafts", { schema: z.array(Draft), signal }));
  const guests = useResource((signal) => api("/api/staff/customers", { schema: Customers, signal }));
  const [writing, setWriting] = useState(false);
  if (!drafts.data || !guests.data) {
    return (
      <Waiting
        error={drafts.error ?? guests.error}
        retry={() => {
          drafts.reload();
          guests.reload();
        }}
      />
    );
  }
  const { segments } = guests.data;
  return (
    <main className="mx-auto max-w-3xl px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4">
        <h1 className="display text-xl">{t.messages}</h1>
        <Button look="primary" onClick={() => setWriting(true)}>
          {t.newDraft}
        </Button>
      </div>
      <Notice>{t.messagesNote}</Notice>
      {drafts.data.length === 0 && <Blank icon="send" text={t.draftsNone} />}
      <ul className="flex flex-col gap-4 pt-4">
        {drafts.data.map((draft) => (
          <DraftCard
            key={draft.id}
            draft={draft}
            recipients={segments.find((s) => s.segment === draft.segment)?.recipients ?? 0}
            onGone={drafts.reload}
          />
        ))}
      </ul>
      <Sheet open={writing} onClose={() => setWriting(false)} title={t.newDraft}>
        {writing && (
          <NewDraft
            reach={Object.fromEntries(segments.map((s) => [s.segment, s.recipients]))}
            onSaved={() => {
              setWriting(false);
              drafts.reload();
            }}
          />
        )}
      </Sheet>
    </main>
  );
}

function DraftCard({ draft, recipients, onGone }: { draft: Draft; recipients: number; onGone: () => void }) {
  const { t, lang } = useLang();
  const zone = useMe().timezone;
  const toast = useToast();
  const [en, setEn] = useState(draft.body_en);
  const [hi, setHi] = useState(draft.body_hi);
  const [stored, setStored] = useState(draft);
  const [busy, setBusy] = useState(false);
  const changed = en !== stored.body_en || hi !== stored.body_hi;
  const path = `/api/staff/drafts/${draft.id}`;

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    try {
      await work();
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
    setBusy(false);
  }

  async function copy(text: string) {
    await copyText(text);
    toast(t.copied);
  }

  return (
    <li className="flex flex-col gap-4 rounded-lg bg-surface p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="display text-lg">{t.segment[draft.segment]}</h2>
        <p className="flex flex-wrap items-center gap-2 text-sm text-muted">
          <Tag>{t.draftBy[draft.source]}</Tag> {dayLabel(dayIn(draft.created_at, zone), lang)}
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {(
          [
            [t.textEn, en, setEn, t.copyEn, "en"],
            [t.textHi, hi, setHi, t.copyHi, "hi"],
          ] as const
        ).map(([label, text, set, copyLabel, language]) => (
          <div key={language} className="flex flex-col gap-2">
            <Field label={label}>
              {(p) => (
                <textarea
                  {...p}
                  lang={language}
                  rows={8}
                  maxLength={600}
                  value={text}
                  onChange={(e) => set(e.target.value)}
                  className={inputClass}
                />
              )}
            </Field>
            <Button onClick={() => run(() => copy(text))} className="self-start">
              <Icon name="copy" size={18} /> {copyLabel}
            </Button>
          </div>
        ))}
      </div>
      {changed && (
        <Button
          look="primary"
          busy={busy}
          disabled={!en.trim() || !hi.trim()}
          className="self-start"
          onClick={() =>
            run(async () => {
              setStored(await api(path, { method: "PUT", body: { body_en: en, body_hi: hi }, schema: Draft }));
              toast(t.saved);
            })
          }
        >
          {t.save}
        </Button>
      )}
      <div className="flex flex-col gap-2 border-t border-line pt-4">
        <p className="tnum font-semibold">{t.recipientsN(recipients)}</p>
        <div className="flex flex-wrap justify-between gap-2">
          {recipients > 0 && (
            <a
              href={`${path}/recipients.csv`}
              download
              className="optical inline-flex min-h-11 items-center gap-2 rounded-md border border-control px-4 text-sm font-semibold"
            >
              <Icon name="download" size={18} /> {t.downloadList}
            </a>
          )}
          <Button
            look="plain"
            busy={busy}
            onClick={() =>
              run(async () => {
                await api(path, { method: "DELETE" });
                onGone();
              })
            }
          >
            <Icon name="trash" size={18} /> {t.deleteDraft}
          </Button>
        </div>
        {recipients > 0 && <p className="text-sm text-muted">{t.downloadNote}</p>}
      </div>
    </li>
  );
}

function NewDraft({ reach, onSaved }: { reach: Record<string, number>; onSaved: () => void }) {
  const { t, name } = useLang();
  const { now } = useBoard();
  const offers = useResource((signal) => api("/api/staff/offers", { schema: z.array(Offer), signal }));
  const assistant = useResource((signal) => api("/api/staff/assistant", { schema: AssistantSettings, signal }));
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  if (!offers.data || !assistant.data) {
    return (
      <Waiting
        error={offers.error ?? assistant.error}
        retry={() => {
          offers.reload();
          assistant.reload();
        }}
      />
    );
  }
  const usable = offers.data.filter((o) => o.active && Date.parse(o.ends_at) > now);
  const canWrite = assistant.data.status === "on";

  return (
    <form
      className="flex flex-col gap-5"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setBusy(true);
        setError(null);
        try {
          await api("/api/staff/drafts", {
            body: {
              segment: form.get("segment"),
              offer_id: form.get("offer") || null,
              source: form.get("assistant") ? "assistant" : "template",
            },
          });
          onSaved();
        } catch (e) {
          setError(e);
          setBusy(false);
        }
      }}
    >
      <fieldset>
        <legend className="pb-2 text-sm font-semibold">{t.draftFor}</legend>
        {SEGMENTS.map((segment, i) => (
          <label key={segment} className="flex cursor-pointer items-start gap-3 border-b border-line py-3 last:border-b-0">
            <input type="radio" name="segment" value={segment} defaultChecked={i === 0} className="mt-0.5 size-5 shrink-0 accent-leaf" />
            <span>
              <span className="font-semibold">{t.segment[segment]}</span>
              <span className="block text-sm text-muted">{t.segmentWhat[segment]}</span>
              <span className="tnum block text-sm">{t.recipientsN(reach[segment] ?? 0)}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <Field label={t.draftOffer}>
        {(p) => (
          <select {...p} name="offer" className={inputClass}>
            <option value="">{t.noOffer}</option>
            {usable.map((o) => (
              <option key={o.id} value={o.id}>
                {name(o)}
              </option>
            ))}
          </select>
        )}
      </Field>
      {canWrite && (
        <label className="flex min-h-11 cursor-pointer items-center gap-3">
          <input type="checkbox" name="assistant" className="size-5 shrink-0 accent-leaf" />
          {t.writeWithAssistant}
        </label>
      )}
      {error !== null && <Notice tone="alert">{errorText(t, error)}</Notice>}
      <Button type="submit" look="primary" big busy={busy}>
        {t.writeDraft}
      </Button>
    </form>
  );
}
