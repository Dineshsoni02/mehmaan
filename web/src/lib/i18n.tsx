"use client";

import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { en, hi, type Strings } from "./strings";

export type Lang = "en" | "hi";

type Value = {
  lang: Lang;
  t: Strings;
  setLang: (lang: Lang) => void;
  /** Picks the right half of a { name_en, name_hi } pair. */
  name: (thing: { name_en: string; name_hi: string }) => string;
};

const Context = createContext<Value | null>(null);

export function saveCookie(name: string, value: string) {
  document.cookie = `${name}=${value}; path=/; max-age=31536000; samesite=lax`;
}

export function LanguageProvider({
  initial,
  cookie,
  children,
}: {
  initial: Lang;
  cookie: string;
  children: React.ReactNode;
}) {
  const [lang, set] = useState(initial);
  const setLang = useCallback(
    (next: Lang) => {
      set(next);
      document.documentElement.lang = next;
      saveCookie(cookie, next);
    },
    [cookie],
  );
  const value = useMemo<Value>(
    () => ({
      lang,
      t: lang === "hi" ? hi : en,
      setLang,
      name: (thing) => (lang === "hi" ? thing.name_hi : thing.name_en) || thing.name_en,
    }),
    [lang, setLang],
  );
  return <Context value={value}>{children}</Context>;
}

export function useLang(): Value {
  const value = useContext(Context);
  if (!value) throw new Error("useLang needs a LanguageProvider");
  return value;
}
