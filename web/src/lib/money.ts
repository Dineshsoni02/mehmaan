/** Paise (an integer) to text, e.g. 129900 to "₹1,299" and 129950 to "₹1,299.50".
 *  Works on the digits, so no rounding can creep in. */
export function rupees(paise: number): string {
  if (!Number.isSafeInteger(paise)) throw new Error("money must be whole paise");
  const digits = String(Math.abs(paise)).padStart(3, "0");
  const fraction = digits.slice(-2);
  const whole = digits.slice(0, -2);
  // Indian grouping: the last three digits, then pairs.
  const head = whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  const grouped = head ? `${head},${whole.slice(-3)}` : whole;
  return `${paise < 0 ? "−" : ""}₹${grouped}${fraction === "00" ? "" : `.${fraction}`}`;
}

/** What someone typed ("250", "250.5") to paise. Null if it is not an amount. */
export function parseRupees(text: string): number | null {
  const match = /^\s*₹?\s*(\d{1,6})(?:\.(\d{1,2}))?\s*$/.exec(text.replaceAll(",", ""));
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
}

/** 25050 to "250.50": the same digits, for an input. */
export function plainAmount(hundredths: number): string {
  const text = String(hundredths).padStart(3, "0");
  return text.endsWith("00") ? text.slice(0, -2) : `${text.slice(0, -2)}.${text.slice(-2)}`;
}
