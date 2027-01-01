"use client";

import { Icon } from "@/components/icons";
import { api } from "@/lib/api";
import { dayIn, dayLabel, timeIn } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { ChatDetail } from "@/lib/schemas";
import { Tag, Waiting } from "../../page-parts";
import { useResource } from "../../shell";

/** One chat, turn by turn: what was said, and every step that led to the answer. All of it
 *  is shown as plain text, whoever wrote it. */
export function Chat({ id }: { id: string }) {
  const { t, lang } = useLang();
  const chat = useResource((signal) => api(`/api/staff/chats/${encodeURIComponent(id)}`, { schema: ChatDetail, signal }));
  const c = chat.data;
  if (!c) return <Waiting error={chat.error} retry={chat.reload} />;
  const time = (moment: string) => timeIn(moment, c.timezone, lang);
  const asked = [
    ...c.tickets.map((x) => ({ at: x.created_at, what: t.requestKind[x.kind], words: x.message, end: x.closed_at ? t.requestDealtWith : null })),
    ...c.approvals.map((x) => ({
      at: x.created_at,
      what: x.action === "give_item" ? t.approvalGift : t.approvalCancel,
      words: x.reason,
      end: t.approvalEnded[x.status] ?? null,
    })),
  ].sort((a, b) => a.at.localeCompare(b.at));

  return (
    <main className="mx-auto flex max-w-3xl flex-col gap-5 px-4 py-4">
      <div>
        <h1 className="display text-xl">{t.table(c.table)}</h1>
        <p className="tnum text-sm text-muted">
          {dayLabel(dayIn(c.started_at, c.timezone), lang)}, {time(c.started_at)}
        </p>
      </div>
      <ol className="flex flex-col gap-5">
        {c.turns.map((turn) => {
          const words = turn.shown.filter((e) => e.kind === "text").map((e) => String(e.text));
          const other = turn.shown.filter((e) => !["text", "done", "failed"].includes(String(e.kind)));
          return (
            <li key={turn.number} className="flex flex-col gap-3 rounded-lg bg-surface p-4">
              <p className="max-w-[85%] self-end rounded-lg bg-leaf-soft px-4 py-2 break-words">
                <span className="sr-only">{t.guest}: </span>
                {turn.message}
              </p>
              {words.length > 0 && (
                <p className="max-w-[85%] break-words">
                  <span className="sr-only">{t.assistant}: </span>
                  {words.join(" ")}
                </p>
              )}
              {turn.error && (
                <p className="flex items-center gap-2 text-sm font-semibold">
                  <Icon name="alert" size={18} className="shrink-0 text-chilli" /> {t.turnFailed(turn.error)}
                </p>
              )}
              {other.length > 0 && (
                <p className="flex flex-wrap items-center gap-1.5 text-sm text-muted">
                  {t.alsoShown}:
                  {other.map((e, i) => (
                    <Tag key={i}>{String(e.kind)}</Tag>
                  ))}
                </p>
              )}
              <details className="text-sm">
                <summary className="tnum min-h-11 cursor-pointer content-center font-semibold">
                  {t.stepsN(turn.steps.length)}
                  <span className="font-normal text-muted">
                    {turn.skill && `, ${turn.skill}`}
                    {turn.seconds !== null && `, ${turn.seconds.toFixed(1)} s`}
                    {`, $${(turn.cost_nano_usd / 1e9).toFixed(4)}`}
                  </span>
                </summary>
                <p className="tnum pb-2 text-muted">{t.tokensN(turn.input_tokens, turn.output_tokens)}</p>
                <ol className="flex flex-col gap-2">
                  {turn.steps.map((step, i) => (
                    <Step key={i} step={step} />
                  ))}
                </ol>
              </details>
            </li>
          );
        })}
      </ol>
      {asked.length > 0 && (
        <section aria-labelledby="asked">
          <h2 id="asked" className="pb-2 font-semibold">
            {t.askedStaff}
          </h2>
          <ul className="flex flex-col gap-2">
            {asked.map((a, i) => (
              <li key={i} className="rounded-lg bg-surface p-4">
                <p className="flex flex-wrap justify-between gap-x-3">
                  <span className="font-semibold">{a.what}</span>
                  <span className="tnum text-sm text-muted">{time(a.at)}</span>
                </p>
                {a.words && <p className="break-words">{a.words}</p>}
                {a.end && <p className="text-sm text-muted">{a.end}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}

function Step({ step }: { step: Record<string, unknown> }) {
  const { tool, model, prompt, ms, in: input, out, args, error } = step;
  return (
    <li className="rounded-sm border border-line px-3 py-2">
      <p className="flex flex-wrap justify-between gap-x-3">
        <span className="font-semibold break-all">{String(tool ?? prompt ?? "")}</span>
        <span className="tnum text-muted">{String(ms ?? 0)} ms</span>
      </p>
      {model !== undefined && (
        <p className="tnum text-muted">
          {String(model)}, {String(input)} / {String(out)}
        </p>
      )}
      {args !== undefined && <pre className="font-sans break-words whitespace-pre-wrap text-muted">{JSON.stringify(args, null, 1)}</pre>}
      {error !== undefined && <p className="break-words text-chilli">{String(error)}</p>}
    </li>
  );
}
