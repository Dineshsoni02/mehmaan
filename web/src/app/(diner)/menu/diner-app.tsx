"use client";

import { useCallback, useEffect, useState } from "react";
import { DishDetails } from "@/components/dish-sheet";
import { MenuBrowser } from "@/components/menu-browser";
import { Blank, Button, LanguageButton, Sheet, ThemeButton } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { Menu, Visit, type Item } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

type Data = { visit: Visit; menu: Menu };

export function DinerApp({ initial }: { initial: Data | null }) {
  const { t, lang, name } = useLang();
  const [data, setData] = useState(initial);
  const [error, setError] = useState<unknown>(null);
  const [open, setOpen] = useState<Item | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [visit, menu] = await Promise.all([
        api("/api/diner/session", { schema: Visit }),
        api("/api/diner/menu", { schema: Menu }),
      ]);
      setData({ visit, menu });
    } catch (e) {
      setError(e);
    }
  }, []);

  useEffect(() => {
    if (!initial) void Promise.resolve().then(load);
  }, [initial, load]);

  if (!data) {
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

  const restaurant = lang === "hi" ? data.visit.restaurant_hi : data.visit.restaurant_en;
  return (
    <>
      <header className="bg-band text-on-band">
        <div className="mx-auto flex max-w-6xl items-start justify-between gap-2 px-4 pt-3 pb-5">
          <div className="min-w-0 pt-2">
            <h1 className="display text-2xl">{restaurant}</h1>
            <p className="mt-2 inline-block rounded-sm bg-haldi px-2.5 pt-1 pb-0 text-sm font-bold text-on-haldi">
              {t.table(data.visit.table)}
            </p>
          </div>
          <div className="flex shrink-0 items-center">
            <LanguageButton className="text-on-band" />
            <ThemeButton cookie="mh_theme" className="text-on-band" />
          </div>
        </div>
      </header>
      <main className="pb-16">
        <MenuBrowser menu={data.menu} onOpen={setOpen} />
      </main>
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={open ? name(open) : ""}>
        {open && <DishDetails item={open} />}
      </Sheet>
    </>
  );
}
