/**
 * The new-order bell, made from oscillators: no sound file, so nothing to license.
 *
 * Browsers refuse to play sound until the person touches the page, and may take the
 * right away again (iPadOS does after a call). `state` is what the browser reports, not
 * what we hope, so the screen can warn whenever the bell would be silent.
 */
type State = "blocked" | "on";

class Bell {
  private context: AudioContext | null = null;
  private listeners = new Set<() => void>();
  state: State = "blocked";
  /** For tests and for the curious: how often it has really rung. */
  rings = 0;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  getState = () => this.state;

  private update = () => {
    const next = this.context?.state === "running" ? "on" : "blocked";
    if (next === this.state) return;
    this.state = next;
    for (const listener of this.listeners) listener();
  };

  /** Works only inside a tap or key press, except where the browser already trusts us.
   *  Rings once when that turns the bell on, so a person hears that it works and how loud. */
  async unlock({ quiet = false } = {}): Promise<boolean> {
    const before = this.state;
    if (!this.context) {
      this.context = new AudioContext();
      this.context.onstatechange = this.update;
    }
    // Without a tap, resume() may stay pending for ever, so it is not waited for alone.
    await Promise.race([
      this.context.resume().catch(() => {}),
      new Promise((resolve) => setTimeout(resolve, 300)),
    ]);
    this.update();
    if (!quiet && before === "blocked" && this.context.state === "running" && this.rings === 0) this.ring();
    return this.state === "on";
  }

  ring() {
    const context = this.context;
    if (!context || context.state !== "running") return;
    this.rings++;
    document.documentElement.dataset.bellRings = String(this.rings);
    const start = context.currentTime + 0.02;
    // Two strikes, high then higher, with the uneven overtones of a metal bell. Most of
    // the energy is between 1 and 4 kHz, where it carries over kitchen noise.
    for (const [delay, pitch] of [
      [0, 1047],
      [0.28, 1319],
      [0.9, 1047],
      [1.18, 1319],
    ]) {
      for (const [ratio, level] of [
        [1, 0.5],
        [2.01, 0.28],
        [2.98, 0.14],
      ]) {
        const tone = context.createOscillator();
        const volume = context.createGain();
        tone.frequency.value = pitch * ratio;
        volume.gain.setValueAtTime(0, start + delay);
        volume.gain.linearRampToValueAtTime(level, start + delay + 0.008);
        volume.gain.exponentialRampToValueAtTime(0.001, start + delay + 0.75);
        tone.connect(volume).connect(context.destination);
        tone.start(start + delay);
        tone.stop(start + delay + 0.8);
      }
    }
  }
}

export const bell = new Bell();
