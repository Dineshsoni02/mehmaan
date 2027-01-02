"use client";

import { newId } from "@/lib/browser";
import * as m from "motion/react-m";
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "@/components/icons";
import { DishCard } from "@/components/menu-browser";
import { Button, Notice, useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { ChatEvent, ChatFeed } from "@/lib/chat-feed";
import { dayLabel } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { rupees } from "@/lib/money";
import type { Assistant, Cart, Item, Menu } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

const MAX_LENGTH = 500;
const enter = { initial: { opacity: 0, y: 8 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.18 } };

type Turn = { number: number; guest: string; text: string; rest: ChatEvent[]; over: boolean };

/** One question with everything that answered it. */
function turnsOf(events: readonly ChatEvent[]): Turn[] {
  const turns = new Map<number, Turn>();
  for (const event of events) {
    const turn = turns.get(event.turn) ?? { number: event.turn, guest: "", text: "", rest: [], over: false };
    turns.set(event.turn, turn);
    if (event.kind === "guest") turn.guest = event.text;
    else if (event.kind === "text") turn.text = `${turn.text} ${event.text}`.trim();
    else if (event.kind === "done") turn.over = true;
    else {
      turn.rest.push(event);
      turn.over ||= event.kind === "failed";
    }
  }
  return [...turns.values()].sort((a, b) => a.number - b.number);
}

export function ChatPanel({
  feed,
  events,
  lost,
  menu,
  cart,
  status,
  action,
  onOpenDish,
  onOpenCart,
}: {
  feed: ChatFeed;
  events: readonly ChatEvent[];
  lost: boolean;
  menu: Menu;
  cart: Cart;
  status: Assistant["assistant"];
  action: (item: Item) => ReactNode;
  onOpenDish: (item: Item) => void;
  onOpenCart: () => void;
}) {
  const { t, lang } = useLang();
  const toast = useToast();
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState<{ text: string; key: string } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const turns = turnsOf(events);
  const waiting = sending !== null || turns.some((turn) => !turn.over);
  const lastCart = turns.findLast((turn) => turn.rest.some((e) => e.kind === "cart"))?.number;
  const on = status === "on";

  // New words stay in sight, unless the guest has scrolled up to read.
  // The order card comes a moment after the words, so a change of the cart counts too.
  const count = `${events.length + (sending ? 1 : 0)} ${cart.totals.total_paise}`;
  const first = useRef(true);
  useEffect(() => {
    const box = end.current?.closest(".overflow-y-auto");
    if (!box) return;
    const near = box.scrollHeight - box.scrollTop - box.clientHeight < 400;
    if (first.current || near) box.scrollTo({ top: box.scrollHeight, behavior: first.current ? "instant" : "smooth" });
    first.current = false;
  }, [count]);

  async function send(text: string) {
    const clean = text.trim();
    if (!clean || sending || !on) return;
    const message = { text: clean, key: newId() };
    setSending(message);
    setDraft("");
    try {
      await api("/api/diner/chat/messages", { body: { text: clean, lang }, key: message.key });
      feed.expect();
    } catch (e) {
      setDraft(clean);
      toast(e instanceof ApiError && e.code === "assistant_unavailable" ? t.assistantDown : errorText(t, e), "alert");
    }
    setSending(null);
  }

  async function person() {
    try {
      await api("/api/diner/chat/person", { method: "POST" });
      toast(t.staffCalled);
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
  }

  return (
    <div className="flex min-h-[60dvh] flex-col gap-5">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted">{t.assistantIs}</p>
        <Button onClick={person} className="shrink-0">
          <Icon name="hand" size={18} /> {t.callPerson}
        </Button>
      </div>

      <div role="log" aria-label={t.assistant} className="flex flex-1 flex-col gap-5">
        {turns.length === 0 && !sending && on && (
          <div className="flex flex-1 flex-col justify-end gap-3">
            <p className="display text-xl">{t.chatHello}</p>
            <ul className="flex flex-col items-start gap-2">
              {t.chatIdeas.map((idea) => (
                <li key={idea}>
                  <button
                    type="button"
                    onClick={() => void send(idea)}
                    className="optical min-h-11 rounded-full border border-control bg-surface px-4 pb-0.5 text-left text-sm font-semibold"
                  >
                    {idea}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {turns.map((turn) => (
          <section key={turn.number} className="flex flex-col gap-3">
            <Guest text={turn.guest} />
            {turn.text && (
              // Plain text on purpose: whatever the model writes, markup stays letters.
              <m.p
                {...enter}
                className="max-w-[88%] self-start rounded-lg rounded-bl-sm border border-line bg-raised px-4 pt-2.5 pb-1.5 whitespace-pre-wrap"
              >
                {turn.text}
              </m.p>
            )}
            {turn.rest.map((event, i) => {
              if (event.kind === "dishes") {
                const items = event.ids.flatMap((id) => menu.items.find((x) => x.id === id) ?? []);
                return (
                  <m.ul key={i} {...enter} className="flex flex-col gap-3">
                    {items.map((item) => (
                      <DishCard key={item.id} item={item} onOpen={() => onOpenDish(item)} action={action(item)} outlined />
                    ))}
                  </m.ul>
                );
              }
              if (event.kind === "approval") return <Answer key={i} event={event} />;
              if (event.kind === "booking") {
                return (
                  <m.div key={i} {...enter} className="rounded-lg border border-line bg-raised p-4">
                    <h3 className="display text-lg">{t.bookTable}</h3>
                    <p className="pb-3">
                      {dayLabel(event.day, lang)}, {t.guestsN(event.party)}
                    </p>
                    <Link
                      href={`/book/${event.slug}?${new URLSearchParams({ party: String(event.party), day: event.day, at: event.starts_at })}`}
                      target="_blank"
                      className="optical inline-flex min-h-11 w-full items-center justify-center rounded-md bg-leaf px-4 text-sm font-semibold text-on-leaf"
                    >
                      {t.openBookingForm}
                    </Link>
                  </m.div>
                );
              }
              if (event.kind === "failed") {
                return (
                  <div key={i} className="flex flex-col items-start gap-2">
                    <Notice tone="alert">
                      {event.code === "interrupted" ? t.chatInterrupted : t.chatBusy}
                    </Notice>
                    {/* Only for the newest question: an old one would be out of place. */}
                    {on && !waiting && turn === turns.at(-1) && (
                      <Button onClick={() => void send(turn.guest)}>{t.chatAgain}</Button>
                    )}
                  </div>
                );
              }
              return null;
            })}
            {turn.number === lastCart && cart.item_count > 0 && <CartCard cart={cart} onOpen={onOpenCart} />}
            {!turn.over && <Thinking />}
          </section>
        ))}
        {sending && !turns.some((turn) => turn.guest === sending.text && !turn.over) && (
          <>
            <Guest text={sending.text} />
            <Thinking />
          </>
        )}
        {!on && <Notice>{t.assistantDown}</Notice>}
        {lost && <Notice tone="alert">{t.chatLost}</Notice>}
      </div>

      <form
        className="sticky bottom-0 -mx-5 -mb-5 border-t border-line bg-surface px-5 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]"
        onSubmit={(event) => {
          event.preventDefault();
          void send(draft);
        }}
      >
        <div className="flex items-center gap-2">
          <label className="min-w-0 flex-1">
            <span className="sr-only">{t.chatInput}</span>
            <input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              maxLength={MAX_LENGTH}
              disabled={!on}
              placeholder={t.chatHint}
              enterKeyHint="send"
              autoComplete="off"
              className="min-h-13 w-full rounded-full border border-control bg-bg px-5 pt-1.5 text-base placeholder:text-muted disabled:opacity-55"
            />
          </label>
          <button
            type="submit"
            aria-label={t.chatSend}
            disabled={!on || !draft.trim() || sending !== null}
            className="grid size-13 shrink-0 place-items-center rounded-full bg-leaf text-on-leaf transition-transform duration-150 active:scale-90 disabled:opacity-55"
          >
            <Icon name="send" />
          </button>
        </div>
        <p className="pt-2 text-xs text-muted">{t.chatNotice}</p>
      </form>
      <p role="status" className="sr-only">
        {waiting ? t.chatThinking : ""}
      </p>
      <div ref={end} className="hidden" />
    </div>
  );
}

function Guest({ text }: { text: string }) {
  return (
    <p className="max-w-[88%] self-end rounded-lg rounded-br-sm bg-leaf-soft px-4 pt-2.5 pb-1.5 whitespace-pre-wrap">{text}</p>
  );
}

/** What staff decided, in words from code. */
function Answer({ event }: { event: Extract<ChatEvent, { kind: "approval" }> }) {
  const { t, name } = useLang();
  const gift = event.action === "give_item";
  const what = gift
    ? name({ name_en: event.dish_en ?? "", name_hi: event.dish_hi ?? event.dish_en ?? "" })
    : t.orderN(event.round ?? 0);
  const good = event.status === "executed";
  const text = gift ? t.giftAnswer : t.cancelAnswer;
  return (
    <m.div {...enter} className={`flex gap-3 rounded-lg p-4 ${good ? "bg-leaf-soft" : "bg-haldi-soft"}`}>
      <Icon name={good ? "check" : "info"} size={22} className="mt-0.5 shrink-0" />
      <p>
        <strong>{what}</strong>
        <span className="block">
          {text[event.status] ?? text.stopped} {event.outcome ? t.approvalWhy[event.outcome] : ""}
        </span>
      </p>
    </m.div>
  );
}

function Thinking() {
  return (
    <p aria-hidden className="flex h-6 items-center gap-1.5">
      {[0, 0.16, 0.32].map((delay) => (
        <span
          key={delay}
          style={{ animationDelay: `${delay}s` }}
          className="size-2 animate-[attention_1.1s_ease-in-out_infinite] rounded-full bg-leaf motion-reduce:animate-none motion-reduce:opacity-60"
        />
      ))}
    </p>
  );
}

/** Always drawn from the real cart, never from what the assistant said about it. */
function CartCard({ cart, onOpen }: { cart: Cart; onOpen: () => void }) {
  const { t, name } = useLang();
  return (
    <m.div {...enter} className="rounded-lg border border-line bg-raised p-4">
      <h3 className="display pb-2 text-lg">{t.yourOrder}</h3>
      <ul className="text-sm">
        {cart.lines.map((line) => (
          <li key={[line.menu_item_id, ...line.option_ids].join()} className="flex gap-2 py-0.5">
            <span className="tnum w-7 shrink-0 font-semibold">{line.quantity}×</span>
            <span className="min-w-0 flex-1">
              {name(line)}
              {line.options.length > 0 && <span className="text-muted"> ({line.options.map(name).join(", ")})</span>}
            </span>
            <span className="tnum">{rupees(line.line_total_paise)}</span>
          </li>
        ))}
      </ul>
      <Button look="primary" className="mt-3 w-full" onClick={onOpen}>
        {t.checkOrder(rupees(cart.totals.total_paise))}
      </Button>
    </m.div>
  );
}
