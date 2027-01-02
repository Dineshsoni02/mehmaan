"use client";

import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { z } from "zod";
import { Amount } from "@/components/amount";
import { DishDetails, OptionPicker } from "@/components/dish-sheet";
import { Icon } from "@/components/icons";
import { MenuBrowser } from "@/components/menu-browser";
import { Toran } from "@/components/toran";
import { flyToBar } from "@/lib/fly";
import { Stepper } from "@/components/stepper";
import { Blank, Button, IconButton, LanguageButton, Sheet, ThemeButton, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ChatFeed } from "@/lib/chat-feed";
import { CartStore, countOf, quantityOf } from "@/lib/cart-store";
import { useLang } from "@/lib/i18n";
import { LiveFeed } from "@/lib/live";
import { rupees } from "@/lib/money";
import { Assistant, Cart, DinerOffer, DinerOrders, GuestMe, Menu, Visit, type DinerOrder, type Item } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useFeed } from "@/lib/use-live";
import { CartPanel } from "./cart-panel";
import { ChatPanel } from "./chat-panel";
import { DetailsPanel } from "./details-panel";
import { isProblem, OrdersPanel, statusText } from "./orders-panel";

type Data = {
  visit: Visit;
  menu: Menu;
  cart: Cart;
  orders: DinerOrders;
  offers: DinerOffer[];
  assistant: Assistant["assistant"];
  me: GuestMe;
};
export type LiveOrders = DinerOrders & { skew: number };

const getMenu = () => api("/api/diner/menu", { schema: Menu });
const getOffers = () => api("/api/diner/offers", { schema: z.array(DinerOffer) });
const getAssistant = async () => (await api("/api/diner/chat", { schema: Assistant })).assistant;
async function getOrders(): Promise<LiveOrders> {
  const orders = await api("/api/diner/orders", { schema: DinerOrders });
  return { ...orders, skew: Date.parse(orders.now) - Date.now() };
}

export function DinerApp({ initial }: { initial: Data | null }) {
  const { t } = useLang();
  const [data, setData] = useState(initial);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [visit, menu, cart, orders, offers, assistant, me] = await Promise.all([
        api("/api/diner/session", { schema: Visit }),
        getMenu(),
        api("/api/diner/cart", { schema: Cart }),
        getOrders(),
        getOffers(),
        getAssistant(),
        api("/api/diner/me", { schema: GuestMe }),
      ]);
      setData({ visit, menu, cart, orders, offers, assistant, me });
    } catch (e) {
      setError(e);
    }
  }, []);

  useEffect(() => {
    if (!initial) void Promise.resolve().then(load);
  }, [initial, load]);

  if (data) return <Ordering data={data} />;
  return (
    <main className="grid min-h-dvh place-items-center">
      {error ? (
        <Blank icon="qr" text={errorText(t, error)} action={<Button onClick={load}>{t.retry}</Button>} />
      ) : (
        <p role="status">{t.loading}</p>
      )}
    </main>
  );
}

function Ordering({ data }: { data: Data }) {
  const { t, lang, name } = useLang();
  const toast = useToast();
  const [menu, setMenu] = useState(data.menu);
  const [dish, setDish] = useState<string | null>(null);
  const [panel, setPanel] = useState<"cart" | "orders" | "chat" | "me" | null>(null);
  const [me, setMe] = useState(data.me);
  const [offers, setOffers] = useState(data.offers);
  const [assistant, setAssistant] = useState(data.assistant);
  const [seen, setSeen] = useState<ReadonlySet<string>>(new Set());

  const [store] = useState(() => new CartStore(data.cart));
  const cart = useSyncExternalStore(store.subscribe, store.get, store.get);

  const menuTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const refreshMenu = useCallback(() => {
    clearTimeout(menuTimer.current);
    menuTimer.current = setTimeout(() => {
      // If this fails the next change or reconnect tries again; submit checks anyway.
      void Promise.all([getMenu().then(setMenu), getOffers().then(setOffers), store.refresh()]).catch(() => {});
    }, 250);
  }, [store]);
  useEffect(() => () => clearTimeout(menuTimer.current), []);

  const refreshAssistant = useCallback(() => void getAssistant().then(setAssistant).catch(() => {}), []);
  const [chat] = useState(
    () =>
      new ChatFeed((event) => {
        // The assistant changes the cart on the server; the screen reads it from there.
        if (event.kind === "cart" || event.kind === "done") void store.refresh().catch(() => {});
        if (event.kind === "failed") refreshAssistant();
      }),
  );
  useEffect(() => chat.start(), [chat]);
  const talk = useSyncExternalStore(chat.subscribe, chat.get, chat.get);

  const live = useFeed(
    () =>
      new LiveFeed<LiveOrders>("/api/diner/stream", getOrders, { ...data.orders, skew: 0 }, (kind) => {
        if (kind === "menu") refreshMenu();
        if (kind === "assistant") refreshAssistant();
      }),
  );
  useEffect(() => {
    store.handleErrors((error) => {
      toast(errorText(t, error), "alert");
      refreshMenu();
    });
  }, [store, t, toast, refreshMenu]);

  if (live.status === "ended") {
    return (
      <main className="grid min-h-dvh place-items-center">
        <Blank icon="qr" text={t.errors.session_ended} />
      </main>
    );
  }

  const orders = live.data?.orders ?? [];
  const problem = orders.find((o) => isProblem(o) && !seen.has(o.id));
  const current = orders.find((o) => o.state !== "served" && o.state !== "rejected" && o.state !== "cancelled");
  const item = menu.items.find((i) => i.id === dish) ?? null;
  const showOrders = () => {
    setSeen(new Set(orders.map((o) => o.id)));
    setPanel("orders");
  };

  const action = (i: Item) => {
    const title = name(i);
    const count = countOf(cart, i.id);
    if (i.option_groups.length === 0 && count > 0) {
      return (
        <Stepper name={title} quantity={count} max={i.portions_left ?? 50} onChange={(n) => store.setQuantity(i.id, [], n)} />
      );
    }
    return (
      <div className="relative">
        <Button
          look="add"
          className="w-full"
          aria-label={t.addNamed(title)}
          onClick={(event) => {
            if (i.option_groups.length) return setDish(i.id);
            flyToBar(event.currentTarget);
            store.setQuantity(i.id, [], 1);
          }}
        >
          {t.add}
        </Button>
        {count > 0 && (
          <span className="tnum pointer-events-none absolute -top-2 -right-2 grid h-7 min-w-7 place-items-center rounded-full bg-leaf px-1 pt-1 text-sm font-bold text-on-leaf">
            <span aria-hidden>{count}</span>
            <span className="sr-only">{t.inCart(count)}</span>
          </span>
        )}
      </div>
    );
  };

  return (
    <>
      <header className="lamplight overflow-hidden bg-band text-on-band">
        <Toran />
        <div className="mx-auto flex max-w-6xl items-start justify-between gap-2 px-4 pt-1 pb-6">
          <div className="min-w-0 pt-2">
            <h1 className="sign text-2xl sm:text-3xl">{lang === "hi" ? data.visit.restaurant_hi : data.visit.restaurant_en}</h1>
            <p className="mt-2 inline-block rounded-sm bg-haldi px-2.5 pt-1 pb-0 text-sm font-bold text-on-haldi">
              {t.table(data.visit.table)}
            </p>
          </div>
          <div className="flex shrink-0 items-center">
            <IconButton icon="person" label={t.yourDetails} className="text-on-band" onClick={() => setPanel("me")} />
            <LanguageButton className="text-on-band" />
            <ThemeButton cookie="mh_theme" className="text-on-band" />
          </div>
        </div>
      </header>
      {/* Room for the bar below, also with an order strip in it. */}
      <main className="pb-44">
        <MenuBrowser menu={menu} vegFirst={data.me.diet === "veg"} onOpen={(i) => setDish(i.id)} action={action} />
      </main>

      {/* A bar of its own, so that nothing floats over a dish or its price. */}
      {(assistant !== "off" || cart.cart.item_count > 0 || orders.length > 0 || live.status === "lost") && (
      <div data-bar="" className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/95 pt-3 backdrop-blur-md pb-[max(0.75rem,env(safe-area-inset-bottom))] shadow-card">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4">
          {live.status === "lost" && (
            <p role="alert" className="optical flex items-center gap-2 rounded-md bg-ink px-3 pb-1.5 text-sm font-semibold text-bg">
              <Icon name="offline" size={18} className="shrink-0" /> {t.reconnecting}
            </p>
          )}
          <p role="status" className="sr-only">
            {orders.length > 0 && `${t.orderN(orders[0].round)}: ${statusText(t, orders[0])}`}
          </p>
          {problem && <StatusStrip order={problem} onClick={showOrders} />}
          {current ? (
            <StatusStrip order={current} onClick={showOrders} />
          ) : (
            !problem && orders.length > 0 && <StatusStrip order={orders[0]} onClick={showOrders} />
          )}
          <div className="flex min-h-13 items-stretch gap-2">
          {assistant !== "off" && cart.cart.item_count === 0 && (
            <p className="min-w-0 flex-1 self-center text-sm text-muted">{t.askWhy}</p>
          )}
          {/* Gone when the owner has switched it off; still there, with an explanation, when
              it is only down for now. */}
          {assistant !== "off" && (
            <button
              type="button"
              onClick={() => {
                refreshAssistant();
                setPanel("chat");
              }}
              className="inline-flex min-h-13 shrink-0 items-center gap-2 rounded-lg border border-leaf bg-leaf-soft px-5 font-semibold text-ink transition-[scale,filter] duration-150 hover:brightness-95 active:scale-[0.97]"
            >
              <Icon name="chat" size={22} />
              <span className="optical">{t.askAssistant}</span>
            </button>
          )}
          <AnimatePresence>
            {cart.cart.item_count > 0 && (
              <m.button
                type="button"
                data-cart=""
                onClick={() => setPanel("cart")}
                initial={{ y: 24, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ type: "spring", stiffness: 420, damping: 34 }}
                className="flex min-h-13 min-w-0 flex-1 items-center justify-between gap-3 rounded-lg bg-leaf px-4 text-on-leaf hover:brightness-110 md:ml-auto md:max-w-md"
              >
                <span className="optical min-w-0 text-left leading-tight font-semibold">
                  {t.viewOrder}, <span className="font-normal">{t.itemsN(cart.cart.item_count)}</span>
                </span>
                <Amount paise={cart.cart.totals.total_paise} className="display optical text-lg" />
              </m.button>
            )}
          </AnimatePresence>
          </div>
        </div>
      </div>
      )}

      <Sheet open={panel === "cart"} onClose={() => setPanel(null)} title={t.yourOrder}>
        {panel === "cart" && (
          <CartPanel
            store={store}
            offers={offers}
            onMenuChanged={refreshMenu}
            onSent={() => {
              void live.feed.refresh();
              setPanel("orders");
            }}
          />
        )}
      </Sheet>
      <Sheet open={panel === "chat"} onClose={() => setPanel(null)} title={t.assistant}>
        {panel === "chat" && (
          <ChatPanel
            feed={chat}
            events={talk.events}
            lost={talk.lost}
            menu={menu}
            cart={cart.cart}
            status={assistant}
            action={action}
            onOpenDish={(i) => setDish(i.id)}
            onOpenCart={() => setPanel("cart")}
          />
        )}
      </Sheet>
      <Sheet open={panel === "me"} onClose={() => setPanel(null)} title={t.yourDetails}>
        {panel === "me" && <DetailsPanel initial={me} onChanged={setMe} menu={menu} action={action} onOpenDish={(i) => setDish(i.id)} />}
      </Sheet>
      <Sheet open={panel === "orders"} onClose={() => setPanel(null)} title={t.orders}>
        {live.data && <OrdersPanel data={live.data} lost={live.status === "lost"} onChanged={() => live.feed.refresh()} />}
      </Sheet>
      {item && <DishSheet key={item.id} item={item} store={store} onClose={() => setDish(null)} />}
    </>
  );
}

function StatusStrip({ order, onClick }: { order: DinerOrder; onClick: () => void }) {
  const { t } = useLang();
  const bad = isProblem(order);
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex min-h-13 items-center gap-3 rounded-lg border px-4 py-1 text-left shadow-card ${bad ? "border-transparent bg-chilli text-on-chilli" : "border-line bg-raised text-ink"}`}
    >
      <Icon name={bad ? "alert" : order.state === "served" ? "check" : "clock"} className="shrink-0" />
      <span className="optical min-w-0 flex-1 text-sm font-semibold">
        {t.orderN(order.round)}: {statusText(t, order)}
      </span>
      <Icon name="up" size={20} className="shrink-0" />
      <span className="sr-only">{t.seeOrders}</span>
    </button>
  );
}

function DishSheet({ item, store, onClose }: { item: Item; store: CartStore; onClose: () => void }) {
  const { t, name } = useLang();
  const cart = useSyncExternalStore(store.subscribe, store.get, store.get);
  const plain = item.option_groups.length === 0;
  const [chosen, setChosen] = useState<Record<string, string[]>>({});
  const [quantity, setQuantity] = useState(() => (plain ? Math.max(1, quantityOf(store.get(), item.id, [])) : 1));
  const options = item.option_groups.flatMap((g) => chosen[g.id] ?? []);
  const missing = item.option_groups.find((g) => (chosen[g.id]?.length ?? 0) < g.min_select);
  const extra = item.option_groups
    .flatMap((g) => g.options)
    .filter((o) => options.includes(o.id))
    .reduce((sum, o) => sum + o.price_delta_paise, 0);

  return (
    <Sheet
      open
      onClose={onClose}
      title={name(item)}
      footer={
        item.available ? (
          <div className="flex items-stretch gap-3">
            <div className="w-36 shrink-0 self-center">
              <Stepper
                name={name(item)}
                quantity={quantity}
                max={item.portions_left ?? 50}
                onChange={(n) => setQuantity(Math.max(1, n))}
              />
            </div>
            <Button
              look="primary"
              className="min-h-13 flex-1"
              disabled={missing !== undefined}
              onClick={() => {
                // A plain dish shows the amount already in the order, so it is set. With
                // options, this is a new helping on top of any like it.
                const before = plain ? 0 : quantityOf(cart, item.id, options);
                store.setQuantity(item.id, options, before + quantity);
                onClose();
              }}
            >
              {missing ? `${name(missing)}: ${t.choose(missing.min_select)}` : t.addFor(rupees((item.price_paise + extra) * quantity))}
            </Button>
          </div>
        ) : (
          <p className="text-center font-semibold">{t.soldOut}</p>
        )
      }
    >
      <DishDetails item={item}>
        {item.option_groups.map((group) => (
          <OptionPicker
            key={group.id}
            group={group}
            chosen={chosen[group.id] ?? []}
            onChange={(next) => setChosen({ ...chosen, [group.id]: next })}
          />
        ))}
      </DishDetails>
    </Sheet>
  );
}
