/** Days and times as the restaurant's clocks show them, wherever the reader is. */
import type { Lang } from "./i18n";

const locale = (lang: Lang) => (lang === "hi" ? "hi-IN-u-nu-latn" : "en-IN");

/** "2026-07-05" */
export const dayIn = (moment: string, timeZone: string) =>
  new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(moment));

export const timeIn = (moment: string, timeZone: string, lang: Lang) =>
  new Intl.DateTimeFormat(locale(lang), { timeZone, hour: "numeric", minute: "2-digit" }).format(new Date(moment));

/** A calendar day has no time zone: it is read and written as UTC. */
export const dayLabel = (day: string, lang: Lang) =>
  new Intl.DateTimeFormat(locale(lang), { timeZone: "UTC", weekday: "long", day: "numeric", month: "long" }).format(
    new Date(`${day}T00:00:00Z`),
  );

export const addDays = (day: string, n: number) => new Date(Date.parse(`${day}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);

/** Minutes since midnight to "23:30", and back. 24:00 and later is the night after. */
export const clock = (minutes: number) =>
  `${String(Math.floor(minutes / 60) % 24).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

export const minutesOf = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));
