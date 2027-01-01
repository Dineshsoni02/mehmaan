"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { CommandPalette, type Command } from "@/components/command-palette";
import { Icon, type IconName } from "@/components/icons";
import { Blank, Button, IconButton, LanguageButton, ThemeButton } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { Me } from "@/lib/schemas";
import { errorText, type Strings } from "@/lib/strings";
import { LiveBoardProvider, useBoard } from "./live-board";

/** Everything that is not needed while the kitchen is busy. */
export const morePages = (t: Strings, owner: boolean): { href: string; label: string; icon: IconName }[] => [
  ...(owner
    ? ([
        { href: "/staff/customers", label: t.customers, icon: "people" },
        { href: "/staff/messages", label: t.messages, icon: "send" },
        { href: "/staff/reports", label: t.reports, icon: "chart" },
        { href: "/staff/chats", label: t.chats, icon: "chat" },
      ] as const)
    : []),
  { href: "/staff/offers", label: t.offers, icon: "tag" },
  { href: "/staff/codes", label: t.printCodes, icon: "print" },
  { href: "/staff/settings", label: t.settings, icon: "cog" },
];

const StaffContext = createContext<Me | null>(null);

export function useMe(): Me {
  const me = useContext(StaffContext);
  if (!me) throw new Error("useMe needs StaffShell");
  return me;
}

export function StaffShell({ children }: { children: React.ReactNode }) {
  const { t } = useLang();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const stop = new AbortController();
    api("/api/staff/me", { schema: Me, signal: stop.signal })
      .then(setMe)
      .catch((e) => {
        if (stop.signal.aborted) return;
        if (e instanceof ApiError && e.status === 401) router.replace("/staff/login");
        else setError(e);
      });
    return () => stop.abort();
  }, [router, attempt]);

  if (!me) {
    return (
      <main className="grid min-h-dvh place-items-center">
        {error ? (
          <Blank
            icon="offline"
            text={errorText(t, error)}
            action={
              <Button
                onClick={() => {
                  setError(null);
                  setAttempt((n) => n + 1);
                }}
              >
                {t.retry}
              </Button>
            }
          />
        ) : (
          <p role="status">{t.loading}</p>
        )}
      </main>
    );
  }

  return (
    <StaffContext value={me}>
      <LiveBoardProvider>
        <Frame me={me}>{children}</Frame>
      </LiveBoardProvider>
    </StaffContext>
  );
}

function Frame({ me, children }: { me: Me; children: React.ReactNode }) {
  const { t, lang } = useLang();
  const router = useRouter();
  const path = usePathname();
  const board = useBoard();
  const [palette, setPalette] = useState(false);
  const waiting = board.orders?.filter((o) => o.state === "awaiting_staff").length ?? 0;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const asking =
    board.tickets.filter((x) => !x.closed_at).length + board.approvals.filter((x) => x.status === "pending").length;
  const booked = board.bookingsWaiting;
  const pages: { href: string; label: string; icon: IconName; count?: number; counted?: string }[] = [
    { href: "/staff/orders", label: t.board, icon: "orders", count: waiting, counted: t.columns.new },
    { href: "/staff/requests", label: t.requests, icon: "hand", count: asking, counted: t.requestsOpen(asking) },
    { href: "/staff/bookings", label: t.bookings, icon: "calendar", count: booked, counted: t.bookingsToAnswer },
    { href: "/staff/menu", label: t.menu, icon: "book" },
    { href: "/staff/tables", label: t.tables, icon: "table" },
    { href: "/staff/more", label: t.moreMenu, icon: "more" },
  ];

  const inMore = !pages.some((p) => path.startsWith(p.href));

  async function signOut() {
    try {
      await board.flush();
      await api("/api/staff/logout", { method: "POST" });
    } finally {
      router.replace("/staff/login");
    }
  }

  const commands: Command[] = [
    ...pages.map((p) => ({ label: p.label, icon: p.icon, run: () => router.push(p.href) })),
    ...morePages(t, me.role === "owner").map((p) => ({ label: p.label, icon: p.icon, run: () => router.push(p.href) })),
    { label: t.signOut, icon: "out", run: signOut },
  ];

  return (
    <>
      <div className="flex min-h-dvh flex-col md:flex-row">
        <nav
          aria-label="mehmaan"
          className="fixed inset-x-0 bottom-0 z-30 flex border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] md:sticky md:top-0 md:h-dvh md:w-24 md:shrink-0 md:flex-col md:border-t-0 md:border-r md:py-3"
        >
          {pages.map((p) => {
            const on = path.startsWith(p.href) || (p.href === "/staff/more" && inMore);
            return (
              <Link
                key={p.href}
                href={p.href}
                aria-current={on ? "page" : undefined}
                className={`relative flex min-h-16 flex-1 flex-col items-center justify-center gap-1 text-xs font-semibold -outline-offset-4 md:min-h-20 md:flex-none ${on ? "text-ink" : "text-muted"}`}
              >
                <span className={`grid h-8 w-14 place-items-center rounded-full ${on ? "bg-leaf-soft" : ""}`}>
                  <Icon name={p.icon} />
                </span>
                {!!p.count && (
                  <span className="tnum optical absolute top-1 left-1/2 ml-3 min-w-6 rounded-full bg-chilli px-1.5 text-center text-xs font-bold text-on-chilli">
                    {p.count}
                    <span className="sr-only"> {p.counted}</span>
                  </span>
                )}
                {p.label}
              </Link>
            );
          })}
        </nav>
        <div className="min-w-0 flex-1 pb-24 md:pb-6">
          {board.alerts}
          <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-2">
            <div className="min-w-0">
              <p className="truncate font-semibold">{lang === "hi" ? me.restaurant_hi : me.restaurant_en}</p>
              <p className="truncate text-xs text-muted">{me.display_name}</p>
            </div>
            <div className="flex shrink-0 items-center">
              <IconButton icon="command" label={`${t.commands} (Ctrl K)`} onClick={() => setPalette(true)} />
              <LanguageButton />
              <ThemeButton cookie="mh_staff_theme" />
              <IconButton icon="out" label={t.signOut} onClick={signOut} />
            </div>
          </header>
          {children}
        </div>
      </div>
      <CommandPalette open={palette} onClose={() => setPalette(false)} commands={commands} />
    </>
  );
}

/** Loads a list and keeps the three states every screen needs. */
export function useResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const router = useRouter();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [turn, setTurn] = useState(0);
  const [loader] = useState(() => load);
  useEffect(() => {
    const stop = new AbortController();
    loader(stop.signal)
      .then((value) => {
        setData(value);
        setError(null);
      })
      .catch((e) => {
        if (stop.signal.aborted) return;
        if (e instanceof ApiError && e.status === 401) router.replace("/staff/login");
        else setError(e);
      });
    return () => stop.abort();
  }, [loader, router, turn]);
  const reload = useCallback(() => setTurn((n) => n + 1), []);
  return { data, setData, error, reload };
}
