import { api } from "./api";
import { Cart } from "./schemas";

export const lineKey = (itemId: string, optionIds: string[]) =>
  [itemId, ...[...optionIds].sort()].join("|");

type Snapshot = { cart: Cart; wanted: ReadonlyMap<string, number> };

/**
 * The cart lives on the server, so a dropped connection or a reload loses nothing. Taps
 * show at once (`wanted`) and are sent one after another; quick taps on the same dish
 * collapse into the last number. Each request says "make it 3", so repeats are harmless.
 */
export class CartStore {
  private snapshot: Snapshot;
  private listeners = new Set<() => void>();
  private sending: Promise<void> | null = null;

  private onError: (error: unknown) => void = () => {};

  constructor(initial: Cart) {
    this.snapshot = { cart: initial, wanted: new Map() };
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  get = () => this.snapshot;
  handleErrors = (handler: (error: unknown) => void) => {
    this.onError = handler;
  };

  private set(change: Partial<Snapshot>) {
    this.snapshot = { ...this.snapshot, ...change };
    for (const listener of this.listeners) listener();
  }

  setQuantity(itemId: string, optionIds: string[], quantity: number) {
    const wanted = new Map(this.snapshot.wanted);
    wanted.set(lineKey(itemId, optionIds), Math.max(0, Math.min(50, quantity)));
    this.set({ wanted });
    this.sending ??= this.send().finally(() => (this.sending = null));
  }

  private async send() {
    for (;;) {
      const next = this.snapshot.wanted.entries().next().value;
      if (!next) return;
      const [key, quantity] = next;
      const [menu_item_id, ...option_ids] = key.split("|");
      let failed: unknown = null;
      let cart = this.snapshot.cart;
      try {
        cart = await api("/api/diner/cart/lines", {
          method: "PUT",
          body: { menu_item_id, option_ids, quantity },
          schema: Cart,
        });
      } catch (error) {
        failed = error;
      }
      const wanted = new Map(this.snapshot.wanted);
      // Keep it if the diner tapped again while this was on its way.
      if (failed || wanted.get(key) === quantity) wanted.delete(key);
      this.set({ cart, wanted });
      if (failed) this.onError(failed);
    }
  }

  async setOffer(offer_id: string | null) {
    await this.sending;
    this.set({ cart: await api("/api/diner/cart/offer", { method: "PUT", body: { offer_id }, schema: Cart }) });
  }

  async refresh() {
    await this.sending;
    const cart = await api("/api/diner/cart", { schema: Cart });
    const now = this.snapshot.cart;
    // An answer that was overtaken by a change is older than what is on the screen.
    if (cart.id === now.id && cart.version < now.version) return;
    this.set({ cart });
  }
}

export function quantityOf({ cart, wanted }: Snapshot, itemId: string, optionIds: string[]): number {
  const key = lineKey(itemId, optionIds);
  return (
    wanted.get(key) ??
    cart.lines.find((l) => lineKey(l.menu_item_id, l.option_ids) === key)?.quantity ??
    0
  );
}

/** How many of a dish in total, whatever its options. */
export function countOf(snapshot: Snapshot, itemId: string): number {
  const all = new Map(
    snapshot.cart.lines.map((l) => [lineKey(l.menu_item_id, l.option_ids), l.quantity]),
  );
  for (const [key, quantity] of snapshot.wanted) all.set(key, quantity);
  let sum = 0;
  for (const [key, quantity] of all) if (key.split("|")[0] === itemId) sum += quantity;
  return sum;
}
