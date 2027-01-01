import { ApiError } from "./api";

type Snapshot<T> = {
  data: T | null;
  /** live: hearing from the server. lost: not. ended: signed out or visit over. */
  status: "connecting" | "live" | "lost" | "ended";
  error: unknown;
};

/** The server speaks at least every 5 seconds; this much silence means it is gone, even
 *  if the browser still believes the connection is open (Wi-Fi dropped, tablet slept). */
const SILENCE_MS = 12_000;
/** A reconnect quicker than this is not worth a banner. */
const GRACE_MS = 1500;

/**
 * A list that stays current. The event stream only says "something changed"; the list
 * itself is then read again. So after any gap, however long, one read puts everything
 * right, and no order can be lost by missing an event.
 */
export class LiveFeed<T extends { cursor: number }> {
  private snapshot: Snapshot<T>;
  private listeners = new Set<() => void>();
  private source: EventSource | null = null;
  private timers = new Map<string, ReturnType<typeof setTimeout>>();
  private reading = false;
  private readAgain = false;
  private running = false;
  private failures = 0;

  constructor(
    private readonly path: string,
    private readonly load: () => Promise<T>,
    initial: T | null,
    private readonly onEvent: (kind: string) => void = () => {},
  ) {
    this.snapshot = { data: initial, status: "connecting", error: null };
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  get = () => this.snapshot;

  private set(change: Partial<Snapshot<T>>) {
    this.snapshot = { ...this.snapshot, ...change };
    for (const listener of this.listeners) listener();
  }

  update(change: (data: T) => T) {
    if (this.snapshot.data) this.set({ data: change(this.snapshot.data) });
  }

  start() {
    this.running = true;
    addEventListener("online", this.reconnectNow);
    addEventListener("offline", this.lose);
    document.addEventListener("visibilitychange", this.onVisible);
    this.connect();
    return () => {
      this.running = false;
      removeEventListener("online", this.reconnectNow);
      removeEventListener("offline", this.lose);
      document.removeEventListener("visibilitychange", this.onVisible);
      for (const timer of this.timers.values()) clearTimeout(timer);
      this.timers.clear();
      this.source?.close();
    };
  }

  private after(name: string, ms: number, run: () => void) {
    clearTimeout(this.timers.get(name));
    this.timers.set(name, setTimeout(run, ms));
  }

  private onVisible = () => {
    if (document.visibilityState === "visible") this.reconnectNow();
  };

  private reconnectNow = () => {
    if (this.running && this.snapshot.status !== "ended") this.connect();
  };

  private connect() {
    this.source?.close();
    const source = new EventSource(`${this.path}?after=${this.snapshot.data?.cursor ?? 0}`);
    this.source = source;
    let first = true;
    const heard = () => {
      if (this.source !== source) return;
      this.failures = 0;
      this.after("silence", SILENCE_MS, this.lose);
      clearTimeout(this.timers.get("banner"));
      if (this.snapshot.status !== "live") this.set({ status: "live" });
      if (first) {
        first = false;
        void this.refresh(); // whatever happened while we were away
      }
    };
    source.addEventListener("beat", heard);
    source.addEventListener("reset", () => {
      heard();
      void this.refresh();
      this.onEvent("menu");
    });
    source.addEventListener("change", (event) => {
      heard();
      void this.refresh();
      this.onEvent((JSON.parse(event.data) as { kind: string }).kind);
    });
    source.addEventListener("ended", () => this.end());
    source.onerror = this.lose;
    this.after("silence", SILENCE_MS, this.lose);
  }

  private lose = () => {
    if (!this.running || this.snapshot.status === "ended") return;
    this.source?.close();
    this.source = null;
    clearTimeout(this.timers.get("silence"));
    if (this.snapshot.status !== "lost") {
      this.after("banner", GRACE_MS, () => this.set({ status: "lost" }));
    }
    this.after("retry", Math.min(5000, 500 * 2 ** this.failures++), () => {
      // A stream cannot say why it failed. The read can: it ends the feed on a 401.
      void this.refresh();
      this.connect();
    });
  };

  private end() {
    this.source?.close();
    for (const timer of this.timers.values()) clearTimeout(timer);
    this.set({ status: "ended" });
  }

  refresh = async (): Promise<void> => {
    if (this.reading) {
      this.readAgain = true; // it may have been read just before the change
      return;
    }
    this.reading = true;
    do {
      this.readAgain = false;
      try {
        this.set({ data: await this.load(), error: null });
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          this.set({ error });
          this.end();
        } else {
          this.set({ error });
          if (this.running) this.after("reread", 3000, () => void this.refresh());
        }
      }
    } while (this.readAgain && this.running);
    this.reading = false;
  };
}
