import { z } from "zod";

/** What the server says happened in the chat. The screen is nothing but these, in order. */
const ChatEvent = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("guest"), turn: z.int(), text: z.string() }),
  z.object({ kind: z.literal("text"), turn: z.int(), text: z.string() }),
  z.object({ kind: z.literal("dishes"), turn: z.int(), ids: z.array(z.uuid()) }),
  z.object({ kind: z.literal("cart"), turn: z.int() }),
  z.object({
    kind: z.literal("approval"),
    turn: z.int(),
    action: z.string(),
    status: z.string(),
    outcome: z.string().nullable(),
    round: z.int().nullable(),
    dish_en: z.string().nullable(),
    dish_hi: z.string().nullable(),
  }),
  z.object({
    kind: z.literal("booking"),
    turn: z.int(),
    slug: z.string(),
    party: z.int(),
    day: z.string(),
    starts_at: z.string(),
  }),
  z.object({ kind: z.literal("done"), turn: z.int() }),
  z.object({ kind: z.literal("failed"), turn: z.int(), code: z.string() }),
]);
export type ChatEvent = z.infer<typeof ChatEvent>;

type Snapshot = { events: readonly (ChatEvent & { seq: number })[]; lost: boolean };

/** Same as on the live board: this much silence means that nobody is there any more. */
const SILENCE_MS = 12_000;

/**
 * Follows one chat. Every event has a number, and a reconnect asks for what comes after the
 * last one seen, so an answer that was cut off goes on where it stopped and nothing shows
 * twice.
 */
export class ChatFeed {
  private snapshot: Snapshot = { events: [], lost: false };
  private listeners = new Set<() => void>();
  private source: EventSource | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private failures = 0;
  private running = false;
  /** Before the first message there is no chat to follow, and a 404 is no fault. */
  private expected = false;

  constructor(private readonly onEvent: (event: ChatEvent) => void = () => {}) {}

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  get = () => this.snapshot;

  private set(change: Partial<Snapshot>) {
    this.snapshot = { ...this.snapshot, ...change };
    for (const listener of this.listeners) listener();
  }

  start() {
    this.running = true;
    addEventListener("online", this.connect);
    this.connect();
    return () => {
      this.running = false;
      removeEventListener("online", this.connect);
      clearTimeout(this.timer);
      this.source?.close();
      this.source = null;
    };
  }

  /** Call after a message was accepted: from now on there must be a stream. */
  expect() {
    this.expected = true;
    if (!this.source) this.connect();
  }

  private connect = () => {
    if (!this.running) return;
    this.source?.close();
    const last = this.snapshot.events.at(-1)?.seq ?? 0;
    const source = new EventSource(`/api/diner/chat/stream?after=${last}`);
    this.source = source;
    const heard = () => {
      this.failures = 0;
      this.expected = true;
      clearTimeout(this.timer);
      this.timer = setTimeout(this.lose, SILENCE_MS);
      if (this.snapshot.lost) this.set({ lost: false });
    };
    source.addEventListener("beat", heard);
    source.addEventListener("chat", (message) => {
      heard();
      const seq = Number(message.lastEventId);
      if (seq <= (this.snapshot.events.at(-1)?.seq ?? 0)) return;
      const parsed = ChatEvent.safeParse(JSON.parse(message.data));
      // A newer server may know kinds that this page does not. Skip them, keep the rest.
      if (!parsed.success) return;
      this.set({ events: [...this.snapshot.events, { ...parsed.data, seq }] });
      this.onEvent(parsed.data);
    });
    source.addEventListener("ended", () => {
      clearTimeout(this.timer);
      source.close();
    });
    source.onerror = this.lose;
  };

  private lose = () => {
    this.source?.close();
    this.source = null;
    clearTimeout(this.timer);
    if (!this.running || !this.expected) return;
    if (this.failures > 0 && !this.snapshot.lost) this.set({ lost: true });
    this.timer = setTimeout(this.connect, Math.min(5000, 400 * 2 ** this.failures++));
  };
}
