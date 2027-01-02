"use client";

import * as m from "motion/react-m";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useLang } from "@/lib/i18n";
import { CHEAP_PAISE, matches, noFilters, type Filters } from "@/lib/menu-search";
import { rupees } from "@/lib/money";
import type { Category, Item, Menu } from "@/lib/schemas";
import { DishArt } from "./dish-art";
import { DietMark, SpiceMark } from "./dish-marks";
import { Icon } from "./icons";
import { Blank, Button, IconButton } from "./ui";

export function MenuBrowser({
  menu,
  onOpen,
  action,
  vegFirst = false,
}: {
  menu: Menu;
  /** Starts with the vegetarian filter on, for a guest who asked for it. */
  vegFirst?: boolean;
  onOpen: (item: Item) => void;
  action?: (item: Item) => ReactNode;
}) {
  const { t, name } = useLang();
  const [filters, setFilters] = useState<Filters>({ ...noFilters, veg: vegFirst });
  const sections = useMemo(
    () =>
      menu.categories
        .map((category) => ({
          category,
          items: menu.items.filter((i) => i.category_id === category.id && matches(i, filters)),
        }))
        .filter((s) => s.items.length > 0),
    [menu, filters],
  );
  const active = Object.values(filters).some(Boolean);

  if (menu.items.length === 0) return <Blank icon="book" text={t.menuEmpty} />;

  return (
    <>
      <div className="mx-auto max-w-6xl px-4 pt-4">
        <label className="relative block">
          <span className="sr-only">{t.search}</span>
          <Icon name="search" className="absolute top-1/2 left-3.5 -translate-y-1/2 text-muted" />
          <input
            type="search"
            value={filters.text}
            onChange={(e) => setFilters({ ...filters, text: e.target.value })}
            placeholder={t.searchHint}
            enterKeyHint="search"
            className="min-h-13 w-full rounded-full border border-control bg-surface pt-1.5 pr-12 pl-12 text-base placeholder:text-muted [&::-webkit-search-cancel-button]:hidden"
          />
          {filters.text && (
            <IconButton
              icon="close"
              label={t.clearSearch}
              className="absolute top-1/2 right-1 -translate-y-1/2"
              onClick={() => setFilters({ ...filters, text: "" })}
            />
          )}
        </label>
        <div role="group" aria-label={t.filters} className="-mx-4 flex gap-2 overflow-x-auto px-4 py-3 [scrollbar-width:none]">
          {(
            [
              ["veg", t.vegOnly],
              ["mild", t.mild],
              ["cheap", t.under(rupees(CHEAP_PAISE))],
              ["vegan", t.veganOnly],
              ["available", t.availableOnly],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={filters[key]}
              onClick={() => setFilters({ ...filters, [key]: !filters[key] })}
              className={`optical inline-flex min-h-11 shrink-0 items-center gap-1.5 rounded-full border px-4 transition-[filter] hover:brightness-95 text-sm font-semibold whitespace-nowrap ${filters[key] ? "border-leaf bg-leaf text-on-leaf" : "border-control bg-surface text-ink"}`}
            >
              {filters[key] && <Icon name="check" size={16} />}
              {label}
            </button>
          ))}
        </div>
      </div>

      {sections.length > 0 && <SectionNav categories={sections.map((s) => s.category)} />}

      <div className="mx-auto max-w-6xl px-4">
        <p role="status" className="sr-only">
          {active && sections.length === 0 ? t.noMatches : ""}
        </p>
        {sections.length === 0 && (
          <Blank
            icon="search"
            text={t.noMatches}
            action={<Button onClick={() => setFilters(noFilters)}>{t.clearFilters}</Button>}
          />
        )}
        {sections.map(({ category, items }) => (
          <section
            key={category.id}
            id={`section-${category.id}`}
            aria-labelledby={`heading-${category.id}`}
            className="scroll-mt-16 pt-8"
          >
            <h2 id={`heading-${category.id}`} className="sign pb-3 text-2xl">
              {name(category)}
            </h2>
            <ul className="grid gap-3 md:grid-cols-3 md:gap-4 xl:grid-cols-4">
              {items.map((item) => (
                <DishCard key={item.id} item={item} onOpen={() => onOpen(item)} action={action?.(item)} />
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}

function SectionNav({ categories }: { categories: Category[] }) {
  const { t, name } = useLang();
  const [current, setCurrent] = useState(categories[0]?.id);
  const bar = useRef<HTMLDivElement>(null);
  const ids = categories.map((c) => c.id).join();

  useEffect(() => {
    const visible = new Set<string>();
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const id = entry.target.id.replace("section-", "");
          if (entry.isIntersecting) visible.add(id);
          else visible.delete(id);
        }
        const first = ids.split(",").find((id) => visible.has(id));
        if (first) setCurrent(first);
      },
      { rootMargin: "-64px 0px -55% 0px" },
    );
    for (const id of ids.split(",")) {
      const section = document.getElementById(`section-${id}`);
      if (section) observer.observe(section);
    }
    return () => observer.disconnect();
  }, [ids]);

  // Keep the current chip in view without moving the page itself.
  useEffect(() => {
    const row = bar.current;
    const chip = row?.querySelector<HTMLElement>("[aria-current]");
    if (row && chip) row.scrollTo({ left: chip.offsetLeft - 16, behavior: "smooth" });
  }, [current]);

  return (
    <nav aria-label={t.categories} className="sticky top-0 z-20 border-b border-line bg-bg/92 backdrop-blur-md">
      <div ref={bar} className="relative mx-auto flex max-w-6xl gap-1 overflow-x-auto px-4 py-1.5 [scrollbar-width:none]">
        {categories.map((category) => {
          const on = category.id === current;
          return (
            <a
              key={category.id}
              href={`#section-${category.id}`}
              aria-current={on ? "true" : undefined}
              className={`relative flex min-h-11 shrink-0 items-center rounded-full px-4 text-sm font-semibold whitespace-nowrap transition-colors duration-200 -outline-offset-2 ${on ? "text-on-leaf" : "text-muted hover:text-ink"}`}
            >
              {on && (
                <m.span
                  aria-hidden
                  layoutId="section"
                  className="absolute inset-0 rounded-full bg-leaf"
                  transition={{ type: "spring", stiffness: 480, damping: 38 }}
                />
              )}
              <span className="optical relative">{name(category)}</span>
            </a>
          );
        })}
      </div>
    </nav>
  );
}

export function DishCard({
  item,
  onOpen,
  action,
  outlined = false,
}: {
  item: Item;
  onOpen: () => void;
  action?: ReactNode;
  /** For a card that lies on a surface of its own colour. */
  outlined?: boolean;
}) {
  const { t, lang, name } = useLang();
  const title = name(item);
  // On wide screens the picture is on top and the button is beside the price.
  const bottom = "md:absolute md:right-3 md:bottom-3 md:w-28";
  return (
    <li className={`group relative flex gap-3 rounded-lg p-3 transition-[translate] duration-200 ease-out hover:-translate-y-1 motion-reduce:hover:translate-y-0 ${outlined ? "" : "md:flex-col-reverse"} ${outlined ? "border border-line bg-raised" : "bg-surface shadow-card"}`}>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex items-center gap-2">
          <DietMark diet={item.diet} />
          <SpiceMark spice={item.spice} />
        </div>
        <h3 className="text-base leading-tight font-semibold">
          {/* The button covers the whole card, so the card itself can be tapped. */}
          <button
            type="button"
            onClick={onOpen}
            aria-label={t.details(title)}
            className="text-left after:absolute after:inset-0 after:rounded-lg focus-visible:outline-none focus-visible:after:outline-3 focus-visible:after:outline-leaf"
          >
            {title}
          </button>
        </h3>
        <p className="line-clamp-2 text-sm text-muted">
          {(lang === "hi" ? item.description_hi : item.description_en) || item.description_en}
        </p>
        <p className={`mt-auto flex flex-wrap items-center gap-x-2 pt-1 ${outlined ? "" : "md:min-h-11 md:pr-32"}`}>
          <span className="display tnum text-lg">{rupees(item.price_paise)}</span>
          {item.available && item.portions_left !== null && (
            <span className="rounded-sm bg-haldi-soft optical px-2 pb-0.5 text-xs font-semibold">
              {t.onlyLeft(item.portions_left)}
            </span>
          )}
        </p>
      </div>
      <div className={`flex w-28 shrink-0 flex-col items-stretch gap-2 ${outlined ? "" : "md:w-full"}`}>
        <DishArt
          art={item.art}
          name={item.name_en}
          sizes={outlined ? "7rem" : "(min-width: 48rem) 22rem, 7rem"}
          className={`h-24 rounded-md ${outlined ? "" : "md:h-40"} ${item.available ? "" : "opacity-60 grayscale"}`}
        />
        {item.available ? (
          // Above the card-wide button.
          action && <div className={`relative z-10 ${outlined ? "" : bottom}`}>{action}</div>
        ) : (
          <span className={`optical grid min-h-11 place-items-center rounded-md bg-sunken text-sm font-semibold ${outlined ? "" : bottom}`}>
            {t.soldOut}
          </span>
        )}
      </div>
    </li>
  );
}
