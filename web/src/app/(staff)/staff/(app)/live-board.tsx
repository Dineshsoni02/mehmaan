"use client";

import { newId } from "@/lib/browser";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { z } from "zod";
import { Icon } from "@/components/icons";
import { Button, useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { bell } from "@/lib/bell";
import { useLang } from "@/lib/i18n";
import { LiveFeed } from "@/lib/live";
import { Board, Inbox, Order, type Approval, type OrderState, type Ticket } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useFeed, useNow } from "@/lib/use-live";

/** How long a step can be taken back. It is sent to the server only after this. */
export const UNDO_MS = 5000;
/** The bell repeats this often until someone reacts. */
const RING_EVERY_MS = 4000;
/** "I've seen it" buys this much quiet. An order that still waits then rings again. */
const QUIET_MS = 60_000;

type LiveBoard = Board & { skew: number; inbox: Inbox };
type Pending = { to: OrderState; table: string; sent: boolean; timer: ReturnType<typeof setTimeout> };
type Value = {
  orders: Order[] | null;
  /** What guests want from a person: open ones first. */
  tickets: Ticket[];
  /** What only a person may decide: open ones first. */
  approvals: Approval[];
  bookingsWaiting: number;
  cursor: number;
  error: unknown;
  /** Now, by the server's clock. 0 before the first tick. */
  now: number;
  act: (order: Order, to: OrderState, reason?: string) => Promise<void>;
  /** Sends every step that is still waiting for its undo time. */
  flush: () => Promise<void>;
  retry: () => void;
  /** The banners: no connection, bell off, new orders. */
  alerts: ReactNode;
};

const BoardContext = createContext<Value | null>(null);
const Moved = z.object({ order: Order, changed: z.boolean() });

export function useBoard(): Value {
  const value = useContext(BoardContext);
  if (!value) throw new Error("useBoard needs LiveBoardProvider");
  return value;
}

async function loadBoard(): Promise<LiveBoard> {
  const [board, inbox] = await Promise.all([
    api("/api/staff/board", { schema: Board }),
    api("/api/staff/inbox", { schema: Inbox }),
  ]);
  return { ...board, inbox, skew: Date.parse(board.now) - Date.now() };
}

const post = (id: string, to: OrderState, reason?: string) =>
  api(`/api/staff/orders/${id}/move`, { body: { to, reason: reason ?? null }, schema: Moved });

/** Wraps every staff screen, so a new order is heard and seen on all of them. */
export function LiveBoardProvider({ children }: { children: ReactNode }) {
  const { t } = useLang();
  const toast = useToast();
  const { feed, data, status, error } = useFeed(() => new LiveFeed<LiveBoard>("/api/staff/stream", loadBoard, null));
  const clock = useNow();
  const now = clock && data ? clock + data.skew : 0;
  const pending = useRef(new Map<string, Pending>());
  const [shown, setShown] = useState<ReadonlyMap<string, Pending>>(new Map());

  const send = useCallback(
    async (id: string, to: OrderState, reason?: string) => {
      try {
        const result = await post(id, to, reason);
        feed.update((b) => ({ ...b, orders: b.orders.map((o) => (o.id === id ? result.order : o)) }));
        if (!result.changed) toast(t.errors.order_moved_on);
      } catch (e) {
        toast(errorText(t, e), "alert");
      }
      await feed.refresh();
    },
    [feed, t, toast],
  );

  const commit = useCallback(
    async (id: string) => {
      const step = pending.current.get(id);
      if (!step) return;
      clearTimeout(step.timer);
      pending.current.delete(id);
      // Too late to undo, but the card keeps its new place until the answer is in.
      setShown((all) => new Map(all).set(id, { ...step, sent: true }));
      await send(id, step.to);
      setShown((all) => {
        const rest = new Map(all);
        if (rest.get(id)?.sent) rest.delete(id);
        return rest;
      });
    },
    [send],
  );

  const act = useCallback(
    async (order: Order, to: OrderState, reason?: string) => {
      // A second step on the same order confirms the first.
      await commit(order.id);
      if (to === "accepted" || to === "rejected" || to === "cancelled") {
        await send(order.id, to, reason);
        return;
      }
      const timer = setTimeout(() => void commit(order.id), UNDO_MS);
      pending.current.set(order.id, { to, table: order.table, sent: false, timer });
      setShown((all) => new Map(all).set(order.id, { to, table: order.table, sent: false, timer }));
    },
    [commit, send],
  );

  const undo = (id: string) => {
    clearTimeout(pending.current.get(id)?.timer);
    pending.current.delete(id);
    setShown((all) => {
      const rest = new Map(all);
      rest.delete(id);
      return rest;
    });
  };

  const flush = useCallback(async () => {
    await Promise.all([...pending.current.keys()].map(commit));
  }, [commit]);

  // Closing the page must not lose a step that was already tapped.
  useEffect(() => {
    const steps = pending.current;
    const sendNow = () => {
      for (const [id, step] of steps) {
        clearTimeout(step.timer);
        void fetch(`/api/staff/orders/${id}/move`, {
          method: "POST",
          keepalive: true,
          headers: {
            "Content-Type": "application/json",
            "X-Requested-With": "mehmaan",
            "Idempotency-Key": newId(),
          },
          body: JSON.stringify({ to: step.to, reason: null }),
        }).catch(() => {});
      }
      steps.clear();
      setShown(new Map());
    };
    addEventListener("pagehide", sendNow);
    return () => removeEventListener("pagehide", sendNow);
  }, []);

  const orders = useMemo(
    () =>
      data?.orders.map((o) => {
        const step = shown.get(o.id);
        return step ? { ...o, state: step.to } : o;
      }) ?? null,
    [data, shown],
  );
  const waiting = orders?.filter((o) => o.state === "awaiting_staff") ?? [];
  const ringing = waiting.filter(
    (o) => !o.acknowledged_at || (now > 0 && now - Date.parse(o.acknowledged_at) > QUIET_MS),
  );

  async function acknowledge() {
    void bell.unlock();
    try {
      await api("/api/staff/board/acknowledge", { body: { order_ids: ringing.map((o) => o.id) } });
      await feed.refresh();
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
  }

  const value: Value = {
    orders,
    tickets: data?.inbox.tickets ?? [],
    approvals: data?.inbox.approvals ?? [],
    bookingsWaiting: data?.inbox.bookings_waiting ?? 0,
    cursor: data?.cursor ?? 0,
    error,
    now,
    act,
    flush,
    retry: () => void feed.refresh(),
    alerts: (
      <Alerts
        status={status}
        signedOut={error instanceof ApiError && error.status === 401}
        ringing={ringing}
        requests={[
          ...(data?.inbox.approvals.filter((x) => x.status === "pending") ?? []),
          ...(data?.inbox.tickets.filter((x) => !x.closed_at) ?? []),
        ]}
        onSeen={acknowledge}
      />
    ),
  };
  return (
    <BoardContext value={value}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-20 z-40 flex flex-col items-center gap-2 px-4 md:bottom-4">
        <AnimatePresence>
          {[...shown].filter(([, step]) => !step.sent).map(([id, step]) => (
            <m.div
              key={id}
              layout="position"
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              className="pointer-events-auto relative flex w-full max-w-sm items-center justify-between gap-3 overflow-hidden rounded-md bg-ink py-1 pr-1 pl-4 text-bg shadow-card"
            >
              <span className="optical text-sm font-semibold">
                {t.movedTo(step.table, t.steps[step.to as keyof typeof t.steps])}
              </span>
              <button
                type="button"
                onClick={() => undo(id)}
                aria-label={`${t.undo}: ${t.table(step.table)}`}
                className="optical inline-flex min-h-12 items-center gap-2 rounded-sm px-4 font-bold underline -outline-offset-4"
              >
                <Icon name="undo" size={20} /> {t.undo}
              </button>
              <m.span
                aria-hidden
                className="absolute inset-x-0 bottom-0 h-1 origin-left bg-haldi"
                initial={{ scaleX: 1 }}
                animate={{ scaleX: 0 }}
                transition={{ duration: UNDO_MS / 1000, ease: "linear" }}
              />
            </m.div>
          ))}
        </AnimatePresence>
      </div>
    </BoardContext>
  );
}

function Alerts({
  status,
  signedOut,
  ringing,
  requests,
  onSeen,
}: {
  status: "connecting" | "live" | "lost" | "ended";
  signedOut: boolean;
  ringing: Order[];
  requests: (Ticket | Approval)[];
  onSeen: () => Promise<void>;
}) {
  const { t } = useLang();
  const path = usePathname();
  const sound = useSyncExternalStore(bell.subscribe, bell.getState, () => "blocked" as const);
  const count = ringing.length;

  // The first touch anywhere also turns the bell on. Some browsers allow it even sooner.
  useEffect(() => {
    void bell.unlock({ quiet: true });
    const unlock = () => void (bell.getState() === "blocked" && bell.unlock());
    addEventListener("pointerup", unlock);
    addEventListener("keydown", unlock);
    return () => {
      removeEventListener("pointerup", unlock);
      removeEventListener("keydown", unlock);
    };
  }, []);

  // Rings at once for each new order, then again and again.
  useEffect(() => {
    if (count === 0 || sound !== "on") return;
    bell.ring();
    const timer = setInterval(() => bell.ring(), RING_EVERY_MS);
    return () => clearInterval(timer);
  }, [count, sound]);

  // A guest who wants a person is heard once, when they ask.
  const newest = requests.map((x) => x.id).sort().join();
  const heard = useRef(newest);
  useEffect(() => {
    const before = heard.current.split(",");
    heard.current = newest;
    if (sound === "on" && newest && newest.split(",").some((id) => !before.includes(id))) bell.ring();
  }, [newest, sound]);

  useEffect(() => {
    if (count === 0) return;
    const before = document.title;
    let on = false;
    const flash = () => {
      on = !on;
      document.title = on ? `(${count}) ${t.newOrders(count)}` : before;
    };
    flash();
    const timer = setInterval(flash, 1000);
    return () => {
      clearInterval(timer);
      document.title = before;
    };
  }, [count, t]);

  // A tablet that falls asleep cannot ring.
  useEffect(() => {
    let lock: WakeLockSentinel | null = null;
    let over = false;
    const stayAwake = async () => {
      if (document.visibilityState !== "visible" || !("wakeLock" in navigator)) return;
      const next = await navigator.wakeLock.request("screen").catch(() => null);
      if (over) void next?.release();
      else lock = next;
    };
    void stayAwake();
    document.addEventListener("visibilitychange", stayAwake);
    return () => {
      over = true;
      document.removeEventListener("visibilitychange", stayAwake);
      void lock?.release();
    };
  }, []);

  const lost = status === "lost" || status === "ended";
  return (
    <div className="sticky top-0 z-30">
      {lost && (
        <div role="alert" className="flex items-center gap-4 bg-chilli px-4 py-4 text-on-chilli">
          <Icon name="offline" size={40} className="shrink-0" />
          <div className="min-w-0 flex-1">
            <p className="display text-lg">{signedOut ? t.signedOut : t.boardOffline}</p>
            <p className="text-sm">{signedOut ? t.signedOutNote : t.boardOfflineNote}</p>
          </div>
          {signedOut && (
            // A full load, so nothing of the old session stays in memory.
            <a href="/staff/login" className="optical inline-flex min-h-12 items-center rounded-md bg-surface px-4 font-semibold text-ink">
              {t.signIn}
            </a>
          )}
        </div>
      )}
      {sound === "blocked" && !signedOut && (
        <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-2 bg-haldi px-4 py-2 text-on-haldi">
          <Icon name="mute" size={28} className="shrink-0" />
          <p className="min-w-48 flex-1 text-sm">
            <strong>{t.soundOff}</strong> {t.soundWhy}
          </p>
          <Button
            look="quiet"
            onClick={() => void bell.unlock()}
          >
            <Icon name="bell" size={20} /> {t.startShift}
          </Button>
        </div>
      )}
      {count > 0 && (
        <div role="alert" className="relative flex flex-wrap items-center gap-x-4 gap-y-2 overflow-hidden bg-chilli px-4 py-3 text-on-chilli">
          <span aria-hidden className="absolute inset-0 animate-[attention_1.2s_ease-in-out_infinite] bg-white/25 motion-reduce:hidden" />
          <Icon name="bell" size={32} className="relative shrink-0" />
          <p className="relative min-w-40 flex-1">
            <span className="display block text-xl">{t.newOrders(count)}</span>
            <span className="text-sm">{[...new Set(ringing.map((o) => t.table(o.table)))].join(", ")}</span>
          </p>
          <div className="relative flex gap-2">
            {!path.startsWith("/staff/orders") && (
              <Link
                href="/staff/orders"
                className="optical inline-flex min-h-11 items-center rounded-md bg-surface px-4 text-sm font-semibold text-ink"
              >
                {t.openBoard}
              </Link>
            )}
            <Button title={t.seenNote} onClick={onSeen}>
              {t.seen}
            </Button>
          </div>
        </div>
      )}
      {requests.length > 0 && !path.startsWith("/staff/requests") && (
        <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-haldi-soft px-4 py-2">
          <Icon name="hand" size={28} className="shrink-0" />
          <p className="min-w-40 flex-1 text-sm">
            <strong className="block">{t.requestsOpen(requests.length)}</strong>
            {[...new Set(requests.map((x) => t.table(x.table)))].join(", ")}
          </p>
          <Link
            href="/staff/requests"
            className="optical inline-flex min-h-11 items-center rounded-md border border-control bg-surface px-4 text-sm font-semibold"
          >
            {t.openRequests}
          </Link>
        </div>
      )}
    </div>
  );
}
